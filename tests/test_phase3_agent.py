"""Comprehensive Phase 3 tests for LangGraph workflow, HITL, and tool calling.

All tests use mocked Gemini and Adzuna responses; no live API calls are made.
"""

from typing import Any
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.config import ConfigurationError, Settings
from app.graph import build_graph, resume_scout_session, start_scout_session
from app.nodes import build_gemini_chat_model, intake_node
from app.state import create_initial_state
from app.tools import AdzunaRateLimitError, adzuna_job_search


class FakeToolCallingLLM:
    """Mock chat model supporting ``bind_tools`` and scripted tool-call responses."""

    def __init__(self, scripted_responses: list[AIMessage]) -> None:
        self._responses = list(scripted_responses)
        self.bound_tools: list[Any] = []
        self.invocations: list[Any] = []

    def bind_tools(self, tools: list[Any]) -> "FakeToolCallingLLM":
        self.bound_tools = list(tools)
        return self

    def invoke(self, messages: Any) -> AIMessage:
        self.invocations.append(messages)
        if self._responses:
            return self._responses.pop(0)
        return AIMessage(content="No further tool calls.")


def _tool_call_message(
    call_id: str,
    job_title: str,
    location: str | None = "Bangalore",
    results_per_page: int = 20,
) -> AIMessage:
    """Create an ``AIMessage`` requesting ``adzuna_job_search``."""
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "adzuna_job_search",
                "args": {
                    "job_title": job_title,
                    "location": location,
                    "results_per_page": results_per_page,
                    "page": 1,
                },
                "id": call_id,
                "type": "tool_call",
            }
        ],
    )


def _synthetic_search_result(
    query: str,
    location: str | None,
    ids: list[str],
) -> dict[str, Any]:
    """Build a synthetic JSON-serializable ``adzuna_job_search`` payload."""
    return {
        "query": query,
        "location": location,
        "page": 1,
        "pages_fetched": 1,
        "results_per_page": 20,
        "total_available": len(ids),
        "raw_count": len(ids),
        "deduplicated_count": len(ids),
        "postings": [
            {
                "job_id": jid,
                "title": f"{query} #{jid}",
                "company": f"Company {jid}",
                "location": location or "India",
                "description": None,
                "redirect_url": f"https://example.org/jobs/{jid}",
                "created_at": None,
                "salary_min": None,
                "salary_max": None,
                "salary_is_predicted": None,
                "contract_type": None,
                "contract_time": None,
                "category": None,
            }
            for jid in ids
        ],
        "is_bounded_sample": True,
    }


# ---------------------------------------------------------------------------
# A. Request handling
# ---------------------------------------------------------------------------


def test_intake_clear_and_ambiguous_requests() -> None:
    """Intake node distinguishes clear requests from missing/ambiguous ones."""
    clear = intake_node(create_initial_state("Data Analyst, Bangalore"))
    assert clear["is_request_clear"] is True
    assert clear["job_title"] == "Data Analyst"
    assert clear["location"] == "Bangalore"

    ambig_both = intake_node(create_initial_state("Engineer, Texas"))
    assert ambig_both["is_request_clear"] is False
    assert ambig_both["job_title"] == "Engineer"
    assert ambig_both["location"] == "Texas"

    missing_loc = intake_node(create_initial_state("Developer"))
    assert missing_loc["is_request_clear"] is False
    assert missing_loc["location"] is None

    missing_role = intake_node(create_initial_state("   "))
    assert missing_role["is_request_clear"] is False
    assert missing_role["job_title"] is None


# ---------------------------------------------------------------------------
# B. Human-in-the-loop (interrupt & Command(resume=...))
# ---------------------------------------------------------------------------


def test_hitl_interrupt_and_resume_with_same_thread_id() -> None:
    """Ambiguous requests pause via interrupt() and resume on the same thread_id."""
    fake_llm = FakeToolCallingLLM(
        [_tool_call_message("call-1", "Software Engineer", "Austin, Texas")]
    )
    graph = build_graph(checkpointer=MemorySaver(), llm_factory=lambda: fake_llm)

    paused = start_scout_session(
        "Engineer, Texas",
        thread_id="thread-hitl-1",
        target_postings=2,
        graph=graph,
    )

    assert "__interrupt__" in paused
    interrupt_value = paused["__interrupt__"][0].value
    assert 1 <= len(interrupt_value["questions"]) <= 3
    assert any("discipline" in q.lower() or "specialization" in q.lower() for q in interrupt_value["questions"])

    # Different thread_id has no checkpoint for the interrupted session
    other_snapshot = graph.get_state({"configurable": {"thread_id": "thread-other"}})
    assert other_snapshot.values == {}
    hitl_snapshot = graph.get_state({"configurable": {"thread_id": "thread-hitl-1"}})
    assert hitl_snapshot.next == ("clarification_node",)

    with patch(
        "app.tools.search_jobs",
        return_value=MagicMock(
            model_dump=lambda mode="json": _synthetic_search_result(
                "Software Engineer", "Austin, Texas", ["101", "102"]
            )
        ),
    ):
        resumed = resume_scout_session(
            {"job_title": "Software Engineer", "location": "Austin, Texas"},
            thread_id="thread-hitl-1",
            graph=graph,
        )

    assert resumed["original_request"] == "Engineer, Texas"
    assert resumed["clarification_completed"] is True
    assert resumed["job_title"] == "Software Engineer"
    assert resumed["location"] == "Austin, Texas"
    assert resumed["search_complete"] is True
    assert resumed["execution_status"] == "completed"
    assert resumed["unique_postings_count"] == 2


def test_hitl_handles_vague_user_answer_gracefully() -> None:
    """Incomplete or vague clarification answers must not crash or loop infinitely."""
    fake_llm = FakeToolCallingLLM([_tool_call_message("call-vague", "Developer", None)])
    graph = build_graph(checkpointer=MemorySaver(), llm_factory=lambda: fake_llm)

    paused = start_scout_session(
        "Developer",
        thread_id="thread-vague",
        target_postings=1,
        graph=graph,
    )
    assert "__interrupt__" in paused

    with patch(
        "app.tools.search_jobs",
        return_value=MagicMock(
            model_dump=lambda mode="json": _synthetic_search_result("Developer", None, ["201"])
        ),
    ):
        resumed = resume_scout_session("not sure", thread_id="thread-vague", graph=graph)

    assert resumed["clarification_completed"] is True
    assert resumed["search_complete"] is True
    assert resumed["unique_postings_count"] == 1


# ---------------------------------------------------------------------------
# C. Tool calling & D. Job collection
# ---------------------------------------------------------------------------


def test_tool_binding_execution_and_deduplication() -> None:
    """Verify @tool binding, mocked LLM tool call execution, and deduplication."""
    assert adzuna_job_search.name == "adzuna_job_search"

    fake_llm = FakeToolCallingLLM(
        [
            _tool_call_message("call-a", "Data Analyst", "Bangalore"),
            _tool_call_message("call-b", "Data Specialist", "Bangalore"),
        ]
    )
    graph = build_graph(checkpointer=MemorySaver(), llm_factory=lambda: fake_llm)

    side_effects = [
        MagicMock(
            model_dump=lambda mode="json": _synthetic_search_result(
                "Data Analyst", "Bangalore", ["1", "2"]
            )
        ),
        MagicMock(
            model_dump=lambda mode="json": _synthetic_search_result(
                "Data Specialist", "Bangalore", ["2", "3"]
            )
        ),
    ]

    with patch("app.tools.search_jobs", side_effect=side_effects):
        result = start_scout_session(
            "Data Analyst, Bangalore",
            thread_id="thread-tool-1",
            target_postings=3,
            graph=graph,
        )

    assert [t.name for t in fake_llm.bound_tools] == ["adzuna_job_search"]
    assert result["search_attempts"] == 2
    assert result["total_retrieved"] == 4
    assert result["unique_postings_count"] == 3
    assert [j.job_id for j in result["collected_jobs"]] == ["1", "2", "3"]
    assert result["enough_postings"] is True
    assert result["execution_status"] == "completed"


# ---------------------------------------------------------------------------
# E. Conditional routing & retry cap (max 2 additional attempts = 3 total)
# ---------------------------------------------------------------------------


def test_retry_cap_never_exceeds_three_total_attempts() -> None:
    """Insufficient postings trigger broadening but stop after 3 total attempts."""
    fake_llm = FakeToolCallingLLM(
        [
            _tool_call_message("call-1", "Quantum ML Architect", "Mysore"),
            _tool_call_message("call-2", "Quantum ML Architect Specialist", "Mysore"),
            _tool_call_message("call-3", "Quantum ML Architect Specialist", None),
            _tool_call_message("call-4", "Should Never Run", None),
        ]
    )
    graph = build_graph(checkpointer=MemorySaver(), llm_factory=lambda: fake_llm)

    empty_result = MagicMock(
        model_dump=lambda mode="json": _synthetic_search_result("Quantum ML Architect", None, [])
    )

    with patch("app.tools.search_jobs", return_value=empty_result):
        result = start_scout_session(
            "Quantum ML Architect, Mysore",
            thread_id="thread-retry-cap",
            target_postings=10,
            graph=graph,
        )

    assert result["search_attempts"] == 3
    assert result["enough_postings"] is False
    assert result["search_complete"] is True
    assert result["execution_status"] == "completed_insufficient_sample"
    assert "Insufficient sample" in (result["error_message"] or "")


# ---------------------------------------------------------------------------
# F. Error handling
# ---------------------------------------------------------------------------


def test_missing_gemini_credentials_reports_clean_error() -> None:
    """Missing GOOGLE_API_KEY must fail cleanly without crashing or leaking secrets."""
    def failing_factory() -> Any:
        return build_gemini_chat_model(Settings(google_api_key=None))

    graph = build_graph(checkpointer=MemorySaver(), llm_factory=failing_factory)
    result = start_scout_session(
        "Data Analyst, Bangalore",
        thread_id="thread-no-gemini",
        graph=graph,
    )

    assert result["execution_status"] == "error"
    assert result["search_complete"] is True
    assert "GOOGLE_API_KEY" in (result["error_message"] or "")


def test_adzuna_tool_error_recorded_without_crashing_graph() -> None:
    """Adzuna API errors inside ToolNode are captured in search_errors gracefully."""
    fake_llm = FakeToolCallingLLM(
        [
            _tool_call_message("call-err-1", "Data Analyst", "Bangalore"),
            _tool_call_message("call-err-2", "Data Specialist", "Bangalore"),
            _tool_call_message("call-err-3", "Data Specialist", None),
        ]
    )
    graph = build_graph(checkpointer=MemorySaver(), llm_factory=lambda: fake_llm)

    with patch(
        "app.tools.search_jobs",
        side_effect=AdzunaRateLimitError("Adzuna API rate limit exceeded (HTTP 429)."),
    ):
        result = start_scout_session(
            "Data Analyst, Bangalore",
            thread_id="thread-adzuna-err",
            target_postings=5,
            graph=graph,
        )

    assert result["search_attempts"] == 3
    assert len(result["search_errors"]) == 3
    assert "429" in result["search_errors"][0]
    assert result["search_complete"] is True
    assert result["execution_status"] == "completed_insufficient_sample"


def test_build_gemini_chat_model_rejects_missing_key() -> None:
    """build_gemini_chat_model must raise ConfigurationError when key is missing."""
    try:
        build_gemini_chat_model(Settings(google_api_key=None))
    except ConfigurationError as exc:
        assert "GOOGLE_API_KEY" in str(exc)
    else:
        raise AssertionError("Expected ConfigurationError when GOOGLE_API_KEY is None")
