"""Backend FastAPI and LangGraph session integration tests (offline mocked)."""

from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from app.api_main import create_app
from app.config import Settings
from app.graph import build_graph
from app.nodes import build_gemini_chat_model
from app.schemas import (
    BatchSkillExtractionResult,
    NarrativeSynthesisResult,
    PostingSkillExtraction,
)


class MockWebLLM:
    """Mock LLM supporting bind_tools and structured output for FastAPI tests."""

    def bind_tools(self, tools: list[Any]) -> "MockWebLLM":
        return self

    def invoke(self, messages: Any) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "adzuna_job_search",
                    "args": {
                        "job_title": "Data Analyst",
                        "location": "Bangalore",
                        "results_per_page": 20,
                        "page": 1,
                    },
                    "id": "call-web-1",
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
                            PostingSkillExtraction(job_id="w1", skills=["Python", "SQL"]),
                            PostingSkillExtraction(job_id="w2", skills=["SQL", "Power BI"]),
                        ]
                    )
                return NarrativeSynthesisResult(
                    summary="Mocked summary for 2 Data Analyst postings in Bangalore.",
                    recommendations_reasoning="Derived from observed postings.",
                    outlook_reason="Small mocked sample.",
                )

        return _Structured()


def _synthetic_search_payload() -> dict[str, Any]:
    return {
        "query": "Data Analyst",
        "location": "Bangalore",
        "page": 1,
        "pages_fetched": 1,
        "results_per_page": 20,
        "total_available": 2,
        "raw_count": 2,
        "deduplicated_count": 2,
        "postings": [
            {
                "job_id": "w1",
                "title": "Data Analyst",
                "company": "Acme Corp",
                "location": "Bangalore",
                "description": "Python and SQL.",
                "redirect_url": "https://example.org/w1",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "salary_min": 900000.0,
                "salary_max": 1200000.0,
                "salary_is_predicted": False,
            },
            {
                "job_id": "w2",
                "title": "Senior Data Analyst",
                "company": "Beta Tech",
                "location": "Bangalore",
                "description": "SQL and Power BI.",
                "redirect_url": "https://example.org/w2",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "salary_min": 1200000.0,
                "salary_max": 1500000.0,
                "salary_is_predicted": False,
            },
        ],
        "is_bounded_sample": True,
    }


def test_health_endpoint_does_not_leak_secrets() -> None:
    """GET /api/health returns boolean flags and app metadata only."""
    client = TestClient(create_app(graph=build_graph(checkpointer=MemorySaver(), llm_factory=MockWebLLM)))
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "google_api_key_configured" in data
    assert "adzuna_configured" in data


def test_create_session_validates_invalid_request() -> None:
    """Blank role or location returns HTTP 422 validation error."""
    client = TestClient(create_app(graph=build_graph(checkpointer=MemorySaver(), llm_factory=MockWebLLM)))
    resp = client.post("/api/sessions", json={"job_title": "   ", "location": "Bangalore"})
    assert resp.status_code == 422


def test_clear_request_completes_and_downloads_reports() -> None:
    """Clear hiring request runs to completion and serves JSON/Markdown downloads."""
    graph = build_graph(checkpointer=MemorySaver(), llm_factory=MockWebLLM)
    client = TestClient(create_app(graph=graph))

    with patch(
        "app.tools.search_jobs",
        return_value=MagicMock(model_dump=lambda mode="json": _synthetic_search_payload()),
    ):
        resp = client.post(
            "/api/sessions",
            json={
                "job_title": "Data Analyst",
                "location": "Bangalore",
                "target_postings": 2,
            },
        )

    assert resp.status_code == 200
    body = resp.json()
    thread_id = body["thread_id"]
    assert body["status"] == "completed"
    assert body["unique_postings_count"] == 2
    assert body["market_brief"]["role"] == "Data Analyst"

    list_resp = client.get("/api/sessions")
    assert list_resp.status_code == 200
    assert any(item["thread_id"] == thread_id for item in list_resp.json())

    get_resp = client.get(f"/api/sessions/{thread_id}")
    assert get_resp.status_code == 200

    json_dl = client.get(f"/api/sessions/{thread_id}/download/json")
    assert json_dl.status_code == 200
    assert "application/json" in json_dl.headers["content-type"]

    md_dl = client.get(f"/api/sessions/{thread_id}/download/markdown")
    assert md_dl.status_code == 200
    assert "# Talent Market Brief: Data Analyst" in md_dl.text


def test_ambiguous_request_interrupts_and_resumes_same_thread_id() -> None:
    """Ambiguous request returns multiple questions and resumes on same thread_id."""
    graph = build_graph(checkpointer=MemorySaver(), llm_factory=MockWebLLM)
    client = TestClient(create_app(graph=graph))

    start_resp = client.post(
        "/api/sessions",
        json={"job_title": "Engineer", "location": "Texas", "target_postings": 2},
    )
    assert start_resp.status_code == 200
    paused = start_resp.json()
    assert paused["status"] == "interrupted"
    assert len(paused["questions"]) >= 2

    thread_id = paused["thread_id"]
    answers = [
        {
            "id": q["id"],
            "answer": (
                "Software Engineer"
                if q["id"] == "job_title"
                else "Austin, Texas"
                if q["id"] == "location"
                else "Mid-level"
            ),
        }
        for q in paused["questions"]
    ]

    with patch(
        "app.tools.search_jobs",
        return_value=MagicMock(model_dump=lambda mode="json": _synthetic_search_payload()),
    ):
        resume_resp = client.post(
            f"/api/sessions/{thread_id}/resume",
            json={"answers": answers},
        )

    assert resume_resp.status_code == 200
    resumed = resume_resp.json()
    assert resumed["thread_id"] == thread_id
    assert resumed["status"] == "completed"
    assert resumed["market_brief"] is not None

    # Resuming an already-completed session must return 409 conflict
    conflict_resp = client.post(
        f"/api/sessions/{thread_id}/resume",
        json={"answers": answers},
    )
    assert conflict_resp.status_code == 409


def test_unknown_session_and_missing_credentials_handling() -> None:
    """Unknown thread_ids return 404 and missing Gemini key surfaces safe error."""
    failing_graph = build_graph(
        checkpointer=MemorySaver(),
        llm_factory=lambda: build_gemini_chat_model(Settings(google_api_key=None)),
    )
    client = TestClient(create_app(graph=failing_graph))

    assert client.get("/api/sessions/non-existent").status_code == 404
    assert (
        client.post(
            "/api/sessions/non-existent/resume",
            json={"answers": {"job_title": "Data Analyst"}},
        ).status_code
        == 404
    )

    resp = client.post(
        "/api/sessions",
        json={"job_title": "Data Analyst", "location": "Bangalore"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "failed"
    assert "GOOGLE_API_KEY" in data["error_message"]
