"""Phase 5 edge-case regression tests for single-posting, malformed LLM, and report caveats."""

from typing import Any
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from app.graph import build_graph, start_scout_session
from app.schemas import TalentMarketBrief


def test_single_posting_and_malformed_llm_structured_output_fallback() -> None:
    """One posting and malformed LLM structured output still produce a valid brief."""
    class MalformedStructuredLLM:
        def bind_tools(self, tools: list[Any]) -> "MalformedStructuredLLM":
            return self

        def invoke(self, messages: Any) -> AIMessage:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "adzuna_job_search",
                        "args": {"job_title": "Data Analyst", "location": "Bangalore", "results_per_page": 20, "page": 1},
                        "id": "call-single-1",
                        "type": "tool_call",
                    }
                ],
            )

        def with_structured_output(self, schema: Any) -> Any:
            class _BrokenStructured:
                def invoke(self, msgs: Any) -> Any:
                    raise ValueError("Simulated malformed structured output")

            return _BrokenStructured()

    single_payload = {
        "query": "Data Analyst",
        "location": "Bangalore",
        "page": 1,
        "pages_fetched": 1,
        "results_per_page": 20,
        "total_available": 1,
        "raw_count": 1,
        "deduplicated_count": 1,
        "postings": [
            {
                "job_id": "single-1",
                "title": "Data Analyst",
                "company": None,
                "location": "Bangalore",
                "description": "SQL and Excel.",
                "redirect_url": None,
                "created_at": None,
                "salary_min": None,
                "salary_max": None,
                "salary_is_predicted": None,
            }
        ],
        "is_bounded_sample": True,
    }

    graph = build_graph(checkpointer=MemorySaver(), llm_factory=MalformedStructuredLLM)
    with patch(
        "app.tools.search_jobs",
        return_value=MagicMock(model_dump=lambda mode="json": single_payload),
    ):
        result = start_scout_session(
            "Data Analyst, Bangalore",
            thread_id="thread-single-malformed",
            target_postings=5,
            graph=graph,
        )

    assert result["execution_status"] == "completed_insufficient_sample"
    brief = TalentMarketBrief.model_validate(result["market_brief"])
    assert brief.demand.total_postings == 1
    assert brief.demand.missing_dates_count == 1
    assert brief.compensation.salary_min is None
    assert brief.recommendations.recommended_salary_min is None
    assert brief.hiring_outlook.category == "Hard to fill"
    assert all(ins.confidence == "Low" for ins in brief.insights)
    assert any("Insufficient sample" in lim for lim in brief.run_notes.limitations)
    assert any("fallback" in err.lower() for err in result["analysis_errors"])
