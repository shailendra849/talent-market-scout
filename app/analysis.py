"""Deterministic market analysis, batching, confidence, and outlook helpers."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import re

from app.schemas import (
    CompensationAnalysis,
    ConfidenceLevel,
    EmployerCount,
    HiringOutlook,
    JobPosting,
    MarketDemandAnalysis,
    MarketInsight,
    MarketRecommendations,
    PostingSkillExtraction,
    SkillInsight,
)
from app.tools import deduplicate_job_postings

DEFAULT_RECENCY_WINDOW_DAYS = 7
DEFAULT_BATCH_SIZE = 200
DEFAULT_MIN_SALARY_SAMPLE_FOR_REC = 3

_INCOMPATIBLE_PERIOD_RE = re.compile(
    r"\b(per\s+hour|/\s*hr|/\s*hour|hourly|per\s+month|/\s*month|monthly|per\s+week|weekly|per\s+day|daily)\b",
    re.IGNORECASE,
)
_FOREIGN_CURRENCY_RE = re.compile(
    r"(\$|€|£|\bUSD\b|\bEUR\b|\bGBP\b)",
    re.IGNORECASE,
)

# Maintainable skill synonym map: maps lowercase variants to canonical names
# without merging distinct technologies (e.g., Java vs JavaScript, SQL vs PostgreSQL).
SKILL_SYNONYMS: dict[str, str] = {
    "py": "Python",
    "python": "Python",
    "python3": "Python",
    "java": "Java",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ecmascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "sql": "SQL",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "mongodb": "MongoDB",
    "mongo": "MongoDB",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "Google Cloud",
    "google cloud": "Google Cloud",
    "google cloud platform": "Google Cloud",
    "azure": "Azure",
    "microsoft azure": "Azure",
    "docker": "Docker",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "dl": "Deep Learning",
    "deep learning": "Deep Learning",
    "data analysis": "Data Analysis",
    "data analytics": "Data Analysis",
    "powerbi": "Power BI",
    "power bi": "Power BI",
    "tableau": "Tableau",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "sklearn": "Scikit-learn",
    "scikit-learn": "Scikit-learn",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "langchain": "LangChain",
    "langgraph": "LangGraph",
    "git": "Git",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "rest api": "REST APIs",
    "rest apis": "REST APIs",
    "restful": "REST APIs",
    "spark": "Apache Spark",
    "apache spark": "Apache Spark",
    "excel": "Excel",
}


@dataclass(frozen=True)
class ConfidenceConfig:
    """Configurable thresholds for evidence-based confidence tagging."""

    high_min_sample: int = 15
    high_min_evidence: int = 5
    medium_min_sample: int = 5
    medium_min_evidence: int = 2


def assess_confidence(
    *,
    evidence_count: int,
    total_sample: int,
    config: ConfidenceConfig | None = None,
) -> ConfidenceLevel:
    """Assign High, Medium, or Low confidence strictly from sample evidence."""
    cfg = config or ConfidenceConfig()
    if total_sample <= 0 or evidence_count <= 0:
        return "Low"
    if total_sample >= cfg.high_min_sample and evidence_count >= cfg.high_min_evidence:
        return "High"
    if total_sample >= cfg.medium_min_sample and evidence_count >= cfg.medium_min_evidence:
        return "Medium"
    return "Low"


def _normalize_employer_name(name: str | None) -> str | None:
    """Collapse whitespace and normalize employer name for grouping."""
    if not name:
        return None
    cleaned = re.sub(r"\s+", " ", name).strip(" ,.-")
    return cleaned or None


def analyze_demand(
    postings: Sequence[JobPosting],
    *,
    recency_window_days: int = DEFAULT_RECENCY_WINDOW_DAYS,
    reference_time: datetime | None = None,
    top_n_employers: int = 5,
) -> MarketDemandAnalysis:
    """Compute demand, recency, top employers, and title variations from unique postings."""
    unique_postings = deduplicate_job_postings(postings)
    total_postings = len(unique_postings)
    now = reference_time or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - timedelta(days=recency_window_days)

    recent_count = 0
    missing_dates = 0
    older_count = 0

    employer_counts: Counter[str] = Counter()
    employer_display: dict[str, str] = {}
    missing_company_count = 0

    title_seen: set[str] = set()
    title_variations: list[str] = []

    for posting in unique_postings:
        if posting.created_at is None:
            missing_dates += 1
        else:
            ts = (
                posting.created_at.replace(tzinfo=timezone.utc)
                if posting.created_at.tzinfo is None
                else posting.created_at.astimezone(timezone.utc)
            )
            if ts >= cutoff:
                recent_count += 1
            else:
                older_count += 1

        norm_emp = _normalize_employer_name(posting.company)
        if norm_emp is None:
            missing_company_count += 1
        else:
            emp_key = norm_emp.lower()
            employer_counts[emp_key] += 1
            employer_display.setdefault(emp_key, norm_emp)

        cleaned_title = re.sub(r"\s+", " ", posting.title).strip()
        if cleaned_title and cleaned_title.lower() not in title_seen:
            title_seen.add(cleaned_title.lower())
            title_variations.append(cleaned_title)

    top_employers = [
        EmployerCount(employer=employer_display[key], posting_count=count)
        for key, count in employer_counts.most_common(top_n_employers)
    ]

    if total_postings == 0:
        recency_summary = "No postings retrieved; recency distribution unavailable."
    else:
        dated_count = total_postings - missing_dates
        recency_summary = (
            f"{recent_count} of {total_postings} unique postings were created within "
            f"the last {recency_window_days} days ({older_count} older; "
            f"{missing_dates} missing created_at timestamp out of {total_postings}, "
            f"{dated_count} dated)."
        )
        if missing_company_count > 0:
            recency_summary += f" {missing_company_count} posting(s) did not disclose an employer."

    coverage_note = (
        f"Metrics reflect a bounded Adzuna India API sample of {total_postings} "
        "unique postings and do not represent the entire job market."
    )

    return MarketDemandAnalysis(
        total_postings=total_postings,
        recent_postings_count=recent_count,
        recency_window_days=recency_window_days,
        missing_dates_count=missing_dates,
        top_employers=top_employers,
        posting_recency_summary=recency_summary,
        title_variations=title_variations[:15],
        source_coverage_note=coverage_note,
    )


def inclusive_percentile(sorted_values: Sequence[float], p: float) -> float | None:
    """Compute percentile ``p`` (0.0 to 1.0) using inclusive linear interpolation."""
    n = len(sorted_values)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_values[0])
    pos = p * (n - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    frac = pos - lo
    return float(sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo]))


def _has_incompatible_salary_metadata(posting: JobPosting, expected_currency: str) -> str | None:
    """Detect incompatible salary period or currency cues in posting text."""
    text = f"{posting.title} {posting.description or ''}"
    if _INCOMPATIBLE_PERIOD_RE.search(text):
        return "incompatible_period"
    if expected_currency.upper() == "INR" and _FOREIGN_CURRENCY_RE.search(text):
        return "incompatible_currency"
    return None


def analyze_compensation(
    postings: Sequence[JobPosting],
    *,
    expected_currency: str | None = "INR",
    expected_period: str | None = "annual",
) -> CompensationAnalysis:
    """Compute deterministic compensation statistics from compatible salary records."""
    unique_postings = deduplicate_job_postings(postings)
    total_postings = len(unique_postings)
    limitations: list[str] = []

    if expected_currency is None or expected_period is None:
        disclosed = sum(
            1
            for p in unique_postings
            if (p.salary_min is not None and p.salary_min > 0)
            or (p.salary_max is not None and p.salary_max > 0)
        )
        pct = round((disclosed / total_postings) * 100, 1) if total_postings else 0.0
        limitations.append(
            "Currency or salary period is not established; comparable salary statistics excluded."
        )
        return CompensationAnalysis(
            currency=None,
            salary_period=None,
            salary_min=None,
            salary_max=None,
            median_salary=None,
            lower_quartile=None,
            upper_quartile=None,
            salary_disclosure_count=disclosed,
            salary_disclosure_percentage=pct,
            comparable_salary_sample_size=0,
            excluded_salary_count=disclosed,
            compensation_limitations=limitations,
        )

    disclosure_count = 0
    excluded_count = 0
    single_bound_count = 0
    comparable_observations: list[float] = []
    observed_mins: list[float] = []
    observed_maxs: list[float] = []

    for posting in unique_postings:
        s_min = posting.salary_min if (posting.salary_min is not None and posting.salary_min > 0) else None
        s_max = posting.salary_max if (posting.salary_max is not None and posting.salary_max > 0) else None
        if s_min is None and s_max is None:
            continue

        disclosure_count += 1
        incompat_reason = _has_incompatible_salary_metadata(posting, expected_currency)
        if incompat_reason is not None:
            excluded_count += 1
            continue

        if s_min is not None and s_max is not None:
            low, high = (s_min, s_max) if s_min <= s_max else (s_max, s_min)
            comparable_observations.append((low + high) / 2.0)
            observed_mins.append(low)
            observed_maxs.append(high)
        else:
            bound = s_min if s_min is not None else s_max
            assert bound is not None
            comparable_observations.append(bound)
            observed_mins.append(bound)
            observed_maxs.append(bound)
            single_bound_count += 1

    disclosure_pct = round((disclosure_count / total_postings) * 100, 1) if total_postings else 0.0
    comparable_count = len(comparable_observations)

    if excluded_count > 0:
        limitations.append(
            f"Excluded {excluded_count} salary record(s) with incompatible or non-{expected_period}/{expected_currency} indicators."
        )
    if single_bound_count > 0:
        limitations.append(
            f"{single_bound_count} comparable posting(s) had only one salary boundary; included as point observations."
        )

    if comparable_count == 0:
        limitations.append(
            "No compatible salary observations available to compute range, median, or quartiles."
        )
        return CompensationAnalysis(
            currency=None,
            salary_period=None,
            salary_min=None,
            salary_max=None,
            median_salary=None,
            lower_quartile=None,
            upper_quartile=None,
            salary_disclosure_count=disclosure_count,
            salary_disclosure_percentage=disclosure_pct,
            comparable_salary_sample_size=0,
            excluded_salary_count=excluded_count,
            compensation_limitations=limitations,
        )

    sorted_obs = sorted(comparable_observations)
    limitations.append(
        f"Assumes Adzuna India salaries are reported in {expected_currency} ({expected_period}) unless flagged otherwise; "
        "percentiles use inclusive linear interpolation."
    )

    return CompensationAnalysis(
        currency=expected_currency,
        salary_period=expected_period,
        salary_min=round(min(observed_mins), 2),
        salary_max=round(max(observed_maxs), 2),
        median_salary=round(inclusive_percentile(sorted_obs, 0.5) or 0.0, 2),
        lower_quartile=round(inclusive_percentile(sorted_obs, 0.25) or 0.0, 2),
        upper_quartile=round(inclusive_percentile(sorted_obs, 0.75) or 0.0, 2),
        salary_disclosure_count=disclosure_count,
        salary_disclosure_percentage=disclosure_pct,
        comparable_salary_sample_size=comparable_count,
        excluded_salary_count=excluded_count,
        compensation_limitations=limitations,
    )


def normalize_skill_name(raw_skill: str) -> str | None:
    """Normalize a raw extracted skill string using the synonym dictionary."""
    cleaned = re.sub(r"\s+", " ", raw_skill).strip(" ,.;:")
    if not cleaned:
        return None
    canonical = SKILL_SYNONYMS.get(cleaned.lower())
    if canonical:
        return canonical
    return cleaned


def aggregate_batch_skills(
    extractions: Sequence[PostingSkillExtraction],
    *,
    total_analysed_postings: int,
    top_n: int = 10,
    confidence_config: ConfidenceConfig | None = None,
) -> list[SkillInsight]:
    """Aggregate extracted skills deterministically, counting each skill at most once per posting."""
    if total_analysed_postings <= 0:
        return []

    skill_postings: dict[str, set[str]] = {}
    for entry in extractions:
        posting_key = entry.job_id.strip()
        seen_in_posting: set[str] = set()
        for raw_skill in entry.skills:
            canonical = normalize_skill_name(raw_skill)
            if not canonical or canonical in seen_in_posting:
                continue
            seen_in_posting.add(canonical)
            skill_postings.setdefault(canonical, set()).add(posting_key)

    ranked = sorted(
        skill_postings.items(),
        key=lambda item: (-len(item[1]), item[0].lower()),
    )[:top_n]

    insights: list[SkillInsight] = []
    for skill_name, posting_ids in ranked:
        count = len(posting_ids)
        pct = round((count / total_analysed_postings) * 100, 1)
        conf = assess_confidence(
            evidence_count=count,
            total_sample=total_analysed_postings,
            config=confidence_config,
        )
        insights.append(
            SkillInsight(
                skill_name=skill_name,
                posting_count=count,
                percentage=pct,
                confidence=conf,
            )
        )
    return insights


def create_posting_batches(
    postings: Sequence[JobPosting],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[list[tuple[str, JobPosting]]]:
    """Split postings into bounded batches while preserving stable posting IDs."""
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1.")

    unique_postings = deduplicate_job_postings(postings)
    indexed: list[tuple[str, JobPosting]] = []
    seen_ids: set[str] = set()
    for idx, posting in enumerate(unique_postings):
        pid = posting.job_id.strip() if posting.job_id else f"row-{idx}"
        if pid in seen_ids:
            pid = f"{pid}-{idx}"
        seen_ids.add(pid)
        indexed.append((pid, posting))

    return [
        indexed[i : i + batch_size]
        for i in range(0, len(indexed), batch_size)
    ]


def determine_hiring_outlook(
    *,
    demand: MarketDemandAnalysis,
    compensation: CompensationAnalysis,
    search_attempts: int,
) -> HiringOutlook:
    """Determine hiring outlook using an explicit evidence-based decision framework."""
    total = demand.total_postings
    employer_count = len(demand.top_employers)

    if total < 5:
        return HiringOutlook(
            category="Hard to fill",
            reason=(
                f"Only {total} unique posting(s) were retrieved across {search_attempts} "
                "search attempt(s), indicating limited observed supply or niche demand."
            ),
        )

    if total >= 15 and employer_count >= 5 and search_attempts <= 2:
        return HiringOutlook(
            category="Favourable",
            reason=(
                f"Active market with {total} unique postings across {employer_count}+ "
                f"employers and {compensation.salary_disclosure_percentage}% salary disclosure."
            ),
        )

    if total < 8 or (search_attempts >= 3 and total < 12) or employer_count <= 2:
        return HiringOutlook(
            category="Hard to fill",
            reason=(
                f"Constrained sample of {total} unique postings across {employer_count} "
                f"disclosed top employer(s) after {search_attempts} search attempt(s)."
            ),
        )

    return HiringOutlook(
        category="Competitive",
        reason=(
            f"Moderate market activity with {total} unique postings across {employer_count} "
            f"top employer(s) and {demand.recent_postings_count} recent posting(s)."
        ),
    )


def build_recommendations(
    *,
    suggested_job_title: str,
    compensation: CompensationAnalysis,
    skills: Sequence[SkillInsight],
    min_salary_sample: int = DEFAULT_MIN_SALARY_SAMPLE_FOR_REC,
) -> MarketRecommendations:
    """Build grounded hiring recommendations without inventing salary bands."""
    top_skills = [s.skill_name for s in skills[:5]]

    if (
        compensation.comparable_salary_sample_size >= min_salary_sample
        and compensation.lower_quartile is not None
        and compensation.upper_quartile is not None
    ):
        rec_min = compensation.lower_quartile
        rec_max = compensation.upper_quartile
        currency = compensation.currency
        period = compensation.salary_period
        reasoning = (
            f"Salary band ({currency} {rec_min:,.0f}–{rec_max:,.0f} {period}) is derived "
            f"from the observed interquartile range (Q1–Q3) across "
            f"{compensation.comparable_salary_sample_size} comparable postings."
        )
    else:
        rec_min = None
        rec_max = None
        currency = None
        period = None
        reasoning = (
            f"Salary band omitted because only {compensation.comparable_salary_sample_size} "
            f"comparable salary observation(s) were available (minimum {min_salary_sample} required)."
        )

    return MarketRecommendations(
        suggested_job_title=suggested_job_title,
        recommended_salary_min=rec_min,
        recommended_salary_max=rec_max,
        currency=currency,
        salary_period=period,
        top_skills=top_skills,
        recommendations_reasoning=reasoning,
    )


def build_deterministic_insights(
    *,
    demand: MarketDemandAnalysis,
    compensation: CompensationAnalysis,
    skills: Sequence[SkillInsight],
    confidence_config: ConfidenceConfig | None = None,
) -> list[MarketInsight]:
    """Generate evidence-backed MarketInsight entries with confidence tags."""
    insights: list[MarketInsight] = []
    total = demand.total_postings

    demand_conf = assess_confidence(
        evidence_count=demand.recent_postings_count or total,
        total_sample=total,
        config=confidence_config,
    )
    insights.append(
        MarketInsight(
            category="Demand",
            finding=(
                f"Retrieved {total} unique postings ({demand.recent_postings_count} within "
                f"the last {demand.recency_window_days} days)."
            ),
            evidence_count=total,
            confidence=demand_conf,
            explanation=(
                f"Confidence is {demand_conf} based on {total} unique retrieved postings "
                f"and {demand.missing_dates_count} missing creation timestamp(s)."
            ),
        )
    )

    comp_conf = assess_confidence(
        evidence_count=compensation.comparable_salary_sample_size,
        total_sample=total,
        config=confidence_config,
    )
    if compensation.median_salary is not None:
        comp_finding = (
            f"Median comparable salary is {compensation.currency} "
            f"{compensation.median_salary:,.0f} ({compensation.salary_period}) "
            f"across {compensation.comparable_salary_sample_size} posting(s)."
        )
    else:
        comp_finding = (
            f"Insufficient compatible salary data ({compensation.salary_disclosure_count} "
            f"disclosed out of {total} postings)."
        )
    insights.append(
        MarketInsight(
            category="Compensation",
            finding=comp_finding,
            evidence_count=compensation.comparable_salary_sample_size,
            confidence=comp_conf,
            explanation=(
                f"Confidence is {comp_conf} based on {compensation.comparable_salary_sample_size} "
                f"comparable salary observation(s) ({compensation.salary_disclosure_percentage}% disclosure)."
            ),
        )
    )

    if skills:
        top = skills[0]
        insights.append(
            MarketInsight(
                category="Skills",
                finding=(
                    f"Top requested skill is {top.skill_name}, appearing in "
                    f"{top.posting_count} posting(s) ({top.percentage}%)."
                ),
                evidence_count=top.posting_count,
                confidence=top.confidence,
                explanation=(
                    f"Confidence is {top.confidence} based on {top.posting_count} supporting "
                    f"posting(s) out of {total} retrieved."
                ),
            )
        )
    else:
        insights.append(
            MarketInsight(
                category="Skills",
                finding="No skill signals could be extracted from the available descriptions.",
                evidence_count=0,
                confidence="Low",
                explanation="Confidence is Low because no job descriptions yielded extractable skills.",
            )
        )

    return insights
