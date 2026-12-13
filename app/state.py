"""Typed LangGraph state definition for Talent Market Scout Agent."""

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from app.schemas import JobPosting

DEFAULT_TARGET_POSTINGS = 15
DEFAULT_RESULTS_PER_PAGE = 20
MAX_SEARCH_ATTEMPTS = 3


class ScoutState(TypedDict):
    """Shared typed state passed between LangGraph nodes.

    Each group separates input capture, human-in-the-loop clarification,
    search planning, bounded job retrieval, routing metadata, and LLM messages.
    """

    # A. Input information
    original_request: str  # Raw user hiring request preserved verbatim.
    job_title: str | None  # Extracted or clarified primary role title.
    location: str | None  # Extracted or clarified target geography.
    seniority: str | None  # Optional seniority level (e.g., Junior, Senior).
    employment_type: str | None  # Optional contract/employment type (e.g., full_time).
    work_mode: str | None  # Optional work mode (e.g., remote, hybrid, onsite).
    currency: str | None  # Optional salary currency preference (e.g., INR).
    additional_preferences: str | None  # Any extra user constraints or clarifications.

    # B. Clarification (Human-in-the-Loop)
    is_request_clear: bool  # Whether role and location are specific enough to search.
    clarification_questions: list[str]  # 1-3 targeted questions shown via interrupt().
    clarification_answers: dict[str, str] | str | None  # Answers returned by Command(resume=...).
    clarification_completed: bool  # Prevents re-interrupting after clarification finishes.

    # C. Search planning
    search_plan: dict[str, Any] | None  # Serialized SearchPlan driving tool calls.
    search_title_variants: list[str]  # Ordered title variants for initial/broadened queries.
    search_location: str | None  # Resolved location filter passed to Adzuna.
    target_postings: int  # Configurable minimum unique postings goal.
    results_per_page: int  # Bounded Adzuna page size per tool call.

    # D. Job retrieval
    collected_jobs: list[JobPosting]  # Deduplicated postings accumulated across attempts.
    total_retrieved: int  # Cumulative raw postings returned before deduplication.
    unique_postings_count: int  # Current count of unique postings in collected_jobs.
    search_attempts: int  # Total search attempts executed (1 initial + up to 2 additional).
    search_history: list[dict[str, Any]]  # Audit trail of queries, attempts, and counts.
    search_errors: list[str]  # Non-fatal tool/API error messages observed during retrieval.

    # E. Routing and status
    enough_postings: bool  # True when unique_postings_count >= target_postings.
    search_complete: bool  # True when retrieval finishes (target met or retry cap hit).
    error_message: str | None  # Fatal or terminal diagnostic message, if any.
    execution_status: str  # Lifecycle status (e.g., initialized, searching, completed).

    # F. Agent messages
    messages: Annotated[list[AnyMessage], add_messages]  # LangGraph-managed tool-calling history.

    # G. Phase 4 market analysis and structured report
    demand_analysis: dict[str, Any] | None  # Serialized MarketDemandAnalysis.
    compensation_analysis: dict[str, Any] | None  # Serialized CompensationAnalysis.
    skill_insights: list[dict[str, Any]]  # Serialized SkillInsight records.
    analysis_batches_processed: int  # Number of posting batches processed.
    analysis_errors: list[str]  # Non-fatal batching or synthesis errors preserved for RunNotes.
    market_brief: dict[str, Any] | None  # Serialized validated TalentMarketBrief.
    report_json: str | None  # Formatted JSON string of TalentMarketBrief.
    report_markdown: str | None  # Rendered Markdown report matching report_json.


def create_initial_state(
    original_request: str,
    *,
    job_title: str | None = None,
    location: str | None = None,
    seniority: str | None = None,
    employment_type: str | None = None,
    work_mode: str | None = None,
    currency: str | None = None,
    additional_preferences: str | None = None,
    target_postings: int = DEFAULT_TARGET_POSTINGS,
    results_per_page: int = DEFAULT_RESULTS_PER_PAGE,
) -> ScoutState:
    """Create a clean, initialized ``ScoutState`` for a new graph thread."""
    return ScoutState(
        original_request=original_request,
        job_title=job_title,
        location=location,
        seniority=seniority,
        employment_type=employment_type,
        work_mode=work_mode,
        currency=currency,
        additional_preferences=additional_preferences,
        is_request_clear=False,
        clarification_questions=[],
        clarification_answers=None,
        clarification_completed=False,
        search_plan=None,
        search_title_variants=[],
        search_location=None,
        target_postings=max(1, target_postings),
        results_per_page=max(1, min(50, results_per_page)),
        collected_jobs=[],
        total_retrieved=0,
        unique_postings_count=0,
        search_attempts=0,
        search_history=[],
        search_errors=[],
        enough_postings=False,
        search_complete=False,
        error_message=None,
        execution_status="initialized",
        messages=[],
        demand_analysis=None,
        compensation_analysis=None,
        skill_insights=[],
        analysis_batches_processed=0,
        analysis_errors=[],
        market_brief=None,
        report_json=None,
        report_markdown=None,
    )
