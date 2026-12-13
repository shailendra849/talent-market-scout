"""Comprehensive Phase 4 tests for market analysis, batching, and reporting.

All tests use synthetic job fixtures and mocked Gemini/Adzuna responses; no live
external API calls are executed.
"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from pydantic import ValidationError
import pytest

from app.analysis import (
    ConfidenceConfig,
    aggregate_batch_skills,
    analyze_compensation,
    analyze_demand,
    assess_confidence,
    build_recommendations,
    create_posting_batches,
    determine_hiring_outlook,
    inclusive_percentile,
    normalize_skill_name,
)
from app.export import export_report_files, render_report_markdown
from app.graph import build_graph, start_scout_session
from app.nodes import make_analyze_market_node
from app.schemas import (
    BatchSkillExtractionResult,
    CompensationAnalysis,
    EmployerCount,
    HiringOutlook,
    JobPosting,
    MarketDemandAnalysis,
    NarrativeSynthesisResult,
    PostingSkillExtraction,
    RunNotes,
    TalentMarketBrief,
)
from app.state import create_initial_state


def _make_posting(
    job_id: str,
    *,
    title: str = "Data Analyst",
    company: str | None = "Acme Corp",
    location: str | None = "Bangalore",
    description: str | None = "SQL and Python required.",
    created_at: datetime | None = None,
    salary_min: float | None = None,
    salary_max: float | None = None,
) -> JobPosting:
    """Create a synthetic JobPosting fixture for offline testing."""
    return JobPosting(
        job_id=job_id,
        title=title,
        company=company,
        location=location,
        description=description,
        created_at=created_at,
        salary_min=salary_min,
        salary_max=salary_max,
    )


# ---------------------------------------------------------------------------
# Demand tests
# ---------------------------------------------------------------------------


def test_demand_analysis_counts_recency_employers_and_duplicates() -> None:
    """Demand analysis deduplicates postings, normalizes employers, and tracks missing dates."""
    now = datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc)
    postings = [
        _make_posting("1", company="  Acme   Tech ", created_at=now - timedelta(days=2)),
        _make_posting("1", company="Acme Tech", created_at=now - timedelta(days=2)),  # duplicate
        _make_posting("2", company="acme tech", created_at=now - timedelta(days=5)),
        _make_posting("3", company="Beta Labs", created_at=now - timedelta(days=15)),
        _make_posting("4", company=None, created_at=None),
    ]

    demand = analyze_demand(postings, recency_window_days=7, reference_time=now)

    assert demand.total_postings == 4
    assert demand.recent_postings_count == 2
    assert demand.missing_dates_count == 1
    assert demand.top_employers[0].employer == "Acme Tech"
    assert demand.top_employers[0].posting_count == 2
    assert "bounded Adzuna India API sample" in demand.source_coverage_note
    assert "1 missing created_at" in demand.posting_recency_summary


# ---------------------------------------------------------------------------
# Compensation tests
# ---------------------------------------------------------------------------


def test_compensation_analysis_median_quartiles_and_midpoints() -> None:
    """Compensation analysis computes midpoints, Q1, median, Q3, and disclosure share."""
    postings = [
        _make_posting("1", salary_min=800000, salary_max=1200000),   # midpoint 1,000,000
        _make_posting("2", salary_min=1200000, salary_max=1600000),  # midpoint 1,400,000
        _make_posting("3", salary_min=1800000, salary_max=2200000),  # midpoint 2,000,000
        _make_posting("4", salary_min=2400000, salary_max=None),     # single bound 2,400,000
        _make_posting("5", salary_min=None, salary_max=None),        # undisclosed
    ]

    comp = analyze_compensation(postings)

    assert comp.currency == "INR"
    assert comp.salary_period == "annual"
    assert comp.salary_disclosure_count == 4
    assert comp.salary_disclosure_percentage == 80.0
    assert comp.comparable_salary_sample_size == 4
    assert comp.salary_min == 800000.0
    assert comp.salary_max == 2400000.0
    assert comp.median_salary == 1700000.0
    assert comp.lower_quartile == inclusive_percentile([1000000, 1400000, 2000000, 2400000], 0.25)
    assert comp.upper_quartile == inclusive_percentile([1000000, 1400000, 2000000, 2400000], 0.75)


def test_compensation_excludes_incompatible_periods_and_unknown_currency() -> None:
    """Incompatible hourly/monthly records and unknown currency/period are excluded."""
    postings = [
        _make_posting("1", description="Pay is 500 per hour", salary_min=500, salary_max=800),
        _make_posting("2", description="Salary $120,000 USD", salary_min=120000, salary_max=140000),
        _make_posting("3", description="Annual package", salary_min=1000000, salary_max=1400000),
    ]

    comp = analyze_compensation(postings)
    assert comp.salary_disclosure_count == 3
    assert comp.comparable_salary_sample_size == 1
    assert comp.excluded_salary_count == 2
    assert comp.median_salary == 1200000.0

    unknown = analyze_compensation(postings, expected_currency=None, expected_period=None)
    assert unknown.comparable_salary_sample_size == 0
    assert unknown.median_salary is None
    assert unknown.lower_quartile is None
    assert unknown.upper_quartile is None


def test_compensation_empty_comparable_sample_returns_nulls() -> None:
    """Missing salaries must yield None statistics, never zero."""
    postings = [_make_posting("1"), _make_posting("2")]
    comp = analyze_compensation(postings)

    assert comp.salary_disclosure_count == 0
    assert comp.salary_disclosure_percentage == 0.0
    assert comp.comparable_salary_sample_size == 0
    assert comp.median_salary is None
    assert comp.salary_min is None
    assert comp.salary_max is None


# ---------------------------------------------------------------------------
# Skill extraction, normalization, and batching (>200 postings)
# ---------------------------------------------------------------------------


def test_skill_normalization_and_once_per_posting_counting() -> None:
    """Synonyms normalize cleanly and each skill counts at most once per posting."""
    assert normalize_skill_name("postgres") == "PostgreSQL"
    assert normalize_skill_name("k8s") == "Kubernetes"
    assert normalize_skill_name("Java") == "Java"
    assert normalize_skill_name("JavaScript") == "JavaScript"

    extractions = [
        PostingSkillExtraction(job_id="p1", skills=["Python", "py", "SQL", "PostgreSQL"]),
        PostingSkillExtraction(job_id="p2", skills=["Python", "Postgres", "AWS"]),
    ]
    skills = aggregate_batch_skills(extractions, total_analysed_postings=2)
    counts = {s.skill_name: (s.posting_count, s.percentage) for s in skills}

    assert counts["Python"] == (2, 100.0)
    assert counts["PostgreSQL"] == (2, 100.0)
    assert counts["SQL"] == (1, 50.0)
    assert counts["AWS"] == (1, 50.0)


def test_batching_splits_above_200_and_preserves_failed_batch_errors() -> None:
    """More than 200 postings split into batches and failed batches are recorded."""
    postings = [
        _make_posting(f"job-{i}", description="Python and SQL experience.")
        for i in range(205)
    ]
    # Add 1 posting with missing description
    postings.append(_make_posting("job-empty", description="   "))

    batches = create_posting_batches(postings, batch_size=200)
    assert len(batches) == 2
    assert len(batches[0]) == 200
    assert len(batches[1]) == 6

    class PartialFailureLLM:
        def __init__(self) -> None:
            self.calls = 0

        def with_structured_output(self, schema: Any) -> "PartialFailureLLM":
            return self

        def invoke(self, messages: Any) -> BatchSkillExtractionResult:
            self.calls += 1
            if self.calls == 1:
                return BatchSkillExtractionResult(
                    extractions=[
                        PostingSkillExtraction(job_id=f"job-{i}", skills=["Python", "SQL"])
                        for i in range(200)
                    ]
                )
            raise RuntimeError("Simulated batch 2 failure")

    node = make_analyze_market_node(llm_factory=PartialFailureLLM, batch_size=200)
    state = create_initial_state("Python Developer, Bangalore")
    state["collected_jobs"] = postings

    result = node(state)
    assert result["analysis_batches_processed"] == 2
    assert any("batch 2 failed" in err for err in result["analysis_errors"])
    assert any("empty or missing descriptions" in err for err in result["analysis_errors"])
    assert result["skill_insights"][0]["skill_name"] == "Python"
    assert result["skill_insights"][0]["posting_count"] == 200


# ---------------------------------------------------------------------------
# Confidence & Hiring Outlook tests
# ---------------------------------------------------------------------------


def test_confidence_levels_and_hiring_outlook_categories() -> None:
    """Confidence tags and all three HiringOutlook categories follow evidence rules."""
    cfg = ConfidenceConfig(high_min_sample=15, high_min_evidence=5, medium_min_sample=5, medium_min_evidence=2)
    assert assess_confidence(evidence_count=6, total_sample=20, config=cfg) == "High"
    assert assess_confidence(evidence_count=3, total_sample=8, config=cfg) == "Medium"
    assert assess_confidence(evidence_count=1, total_sample=3, config=cfg) == "Low"

    comp = CompensationAnalysis(
        salary_disclosure_count=5,
        salary_disclosure_percentage=50.0,
        comparable_salary_sample_size=5,
        lower_quartile=1000000.0,
        upper_quartile=1500000.0,
        currency="INR",
        salary_period="annual",
    )

    fav = determine_hiring_outlook(
        demand=MarketDemandAnalysis(
            total_postings=20,
            recent_postings_count=10,
            top_employers=[EmployerCount(employer=f"Emp {i}", posting_count=2) for i in range(5)],
            posting_recency_summary="ok",
            source_coverage_note="bounded",
        ),
        compensation=comp,
        search_attempts=1,
    )
    assert fav.category == "Favourable"

    comp_outlook = determine_hiring_outlook(
        demand=MarketDemandAnalysis(
            total_postings=10,
            recent_postings_count=4,
            top_employers=[EmployerCount(employer=f"Emp {i}", posting_count=2) for i in range(3)],
            posting_recency_summary="ok",
            source_coverage_note="bounded",
        ),
        compensation=comp,
        search_attempts=2,
    )
    assert comp_outlook.category == "Competitive"

    hard = determine_hiring_outlook(
        demand=MarketDemandAnalysis(
            total_postings=3,
            recent_postings_count=1,
            top_employers=[EmployerCount(employer="Emp 1", posting_count=3)],
            posting_recency_summary="ok",
            source_coverage_note="bounded",
        ),
        compensation=comp,
        search_attempts=3,
    )
    assert hard.category == "Hard to fill"

    # Recommendations omit salary band when sample < 3
    low_comp = CompensationAnalysis(
        salary_disclosure_count=1,
        salary_disclosure_percentage=50.0,
        comparable_salary_sample_size=1,
    )
    rec = build_recommendations(suggested_job_title="Data Analyst", compensation=low_comp, skills=[])
    assert rec.recommended_salary_min is None
    assert rec.recommended_salary_max is None


# ---------------------------------------------------------------------------
# Report validation, JSON & Markdown export, and full Phase 3->4 integration
# ---------------------------------------------------------------------------


def test_report_validation_and_non_overwriting_export(tmp_path: Path) -> None:
    """TalentMarketBrief validates fields, exports JSON/Markdown, and avoids overwrites."""
    with pytest.raises(ValidationError):
        HiringOutlook(category="Impossible", reason="Invalid")  # type: ignore[arg-type]

    brief = TalentMarketBrief(
        role="Data Analyst",
        location="Bangalore",
        generated_at=datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc),
        summary="Synthetic test summary.",
        demand=MarketDemandAnalysis(
            total_postings=2,
            recent_postings_count=2,
            top_employers=[EmployerCount(employer="Acme", posting_count=2)],
            posting_recency_summary="2 recent.",
            source_coverage_note="Bounded test sample.",
        ),
        compensation=CompensationAnalysis(
            salary_disclosure_count=0,
            salary_disclosure_percentage=0.0,
            comparable_salary_sample_size=0,
        ),
        skills=[],
        insights=[],
        recommendations=build_recommendations(
            suggested_job_title="Data Analyst",
            compensation=CompensationAnalysis(
                salary_disclosure_count=0,
                salary_disclosure_percentage=0.0,
                comparable_salary_sample_size=0,
            ),
            skills=[],
        ),
        hiring_outlook=HiringOutlook(category="Hard to fill", reason="Small test sample."),
        run_notes=RunNotes(
            original_request="Data Analyst, Bangalore",
            postings_analysed=2,
            search_attempts=1,
        ),
    )

    p1_json, p1_md = export_report_files(brief, tmp_path, base_name="sample-report")
    p2_json, p2_md = export_report_files(brief, tmp_path, base_name="sample-report")

    assert p1_json.exists() and p1_md.exists()
    assert p2_json.exists() and p2_md.exists()
    assert p1_json != p2_json

    loaded = json.loads(p1_json.read_text(encoding="utf-8"))
    assert loaded["role"] == "Data Analyst"
    assert loaded["recommendations"]["recommended_salary_min"] is None
    md_text = render_report_markdown(brief)
    assert "# Talent Market Brief: Data Analyst" in md_text
    assert "Hard to fill" in md_text


def test_full_phase3_to_phase4_mocked_graph_execution() -> None:
    """Full graph runs Phase 3 retrieval into Phase 4 analysis and validated brief."""
    class FullMockLLM:
        def __init__(self) -> None:
            self.tool_called = False

        def bind_tools(self, tools: list[Any]) -> "FullMockLLM":
            return self

        def invoke(self, messages: Any) -> AIMessage:
            self.tool_called = True
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "adzuna_job_search",
                        "args": {"job_title": "Data Analyst", "location": "Bangalore", "results_per_page": 20, "page": 1},
                        "id": "call-p4-1",
                        "type": "tool_call",
                    }
                ],
            )

        def with_structured_output(self, schema: Any) -> Any:
            class _Structured:
                def invoke(self, msgs: Any) -> Any:
                    if schema is BatchSkillExtractionResult:
                        return BatchSkillExtractionResult(
                            extractions=[
                                PostingSkillExtraction(job_id="10", skills=["Python", "SQL"]),
                                PostingSkillExtraction(job_id="11", skills=["SQL", "Power BI"]),
                                PostingSkillExtraction(job_id="12", skills=["Python", "Tableau"]),
                            ]
                        )
                    return NarrativeSynthesisResult(
                        summary="Synthetic sample of 3 Data Analyst postings in Bangalore shows active SQL and Python demand.",
                        recommendations_reasoning="Target Q1-Q3 INR band and highlight SQL and Python.",
                        outlook_reason="Small sample size indicates a Hard to fill or narrow search window.",
                    )

            return _Structured()

    synthetic_payload = {
        "query": "Data Analyst",
        "location": "Bangalore",
        "page": 1,
        "pages_fetched": 1,
        "results_per_page": 20,
        "total_available": 3,
        "raw_count": 3,
        "deduplicated_count": 3,
        "postings": [
            {
                "job_id": "10",
                "title": "Data Analyst",
                "company": "Acme Analytics",
                "location": "Bangalore",
                "description": "Python and SQL required.",
                "redirect_url": "https://example.org/10",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "salary_min": 900000.0,
                "salary_max": 1300000.0,
                "salary_is_predicted": False,
            },
            {
                "job_id": "11",
                "title": "Senior Data Analyst",
                "company": "Beta Insights",
                "location": "Bangalore",
                "description": "SQL and Power BI.",
                "redirect_url": "https://example.org/11",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "salary_min": 1200000.0,
                "salary_max": 1600000.0,
                "salary_is_predicted": False,
            },
            {
                "job_id": "12",
                "title": "Business Data Analyst",
                "company": "Gamma Corp",
                "location": "Bangalore",
                "description": "Python and Tableau.",
                "redirect_url": "https://example.org/12",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "salary_min": 1400000.0,
                "salary_max": 1800000.0,
                "salary_is_predicted": False,
            },
        ],
        "is_bounded_sample": True,
    }

    graph = build_graph(checkpointer=MemorySaver(), llm_factory=FullMockLLM)
    with patch(
        "app.tools.search_jobs",
        return_value=MagicMock(model_dump=lambda mode="json": synthetic_payload),
    ):
        result = start_scout_session(
            "Data Analyst, Bangalore",
            thread_id="thread-p4-e2e",
            target_postings=3,
            graph=graph,
        )

    assert result["execution_status"] == "completed"
    assert result["market_brief"] is not None
    brief = TalentMarketBrief.model_validate(result["market_brief"])
    assert brief.demand.total_postings == 3
    assert brief.compensation.comparable_salary_sample_size == 3
    assert brief.compensation.median_salary == 1400000.0
    assert brief.skills[0].skill_name in {"Python", "SQL"}
    assert result["report_json"] is not None
    assert result["report_markdown"] is not None
    assert "# Talent Market Brief: Data Analyst" in result["report_markdown"]
