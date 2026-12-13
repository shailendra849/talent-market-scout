"""In-memory session manager wrapping the existing LangGraph compiled_graph."""

from datetime import datetime, timezone
from threading import Lock
from typing import Any
import uuid

from langgraph.types import Command

from app.api.schemas import (
    ClarificationQuestionItem,
    ScoutResumeRequest,
    ScoutStartRequest,
    SessionResponse,
    SessionStatus,
    SessionSummary,
)
from app.graph import compiled_graph
from app.state import create_initial_state


class SessionNotFoundError(KeyError):
    """Raised when a requested thread_id does not exist in the session store."""


class SessionStateConflictError(ValueError):
    """Raised when an operation is invalid for the session's current status."""


def _classify_question(
    question_text: str,
    index: int,
    used_ids: set[str],
    current_job_title: str | None,
    current_location: str | None,
) -> ClarificationQuestionItem:
    """Map a LangGraph interrupt() question string to a structured UI field."""
    lowered = question_text.lower()
    if any(tok in lowered for tok in ("discipline", "specialization", "job title", "role")):
        base_id, label, current_val = "job_title", "Role / Specialization", current_job_title
    elif any(tok in lowered for tok in ("city", "location")):
        base_id, label, current_val = "location", "Target Location", current_location
    elif "seniority" in lowered:
        base_id, label, current_val = "seniority", "Seniority Level", None
    else:
        base_id, label, current_val = f"extra_{index}", f"Clarification {index + 1}", None

    qid = base_id if base_id not in used_ids else f"{base_id}_{index}"
    used_ids.add(qid)
    return ClarificationQuestionItem(
        id=qid,
        label=label,
        question=question_text,
        current_value=current_val,
    )


def _extract_interrupt_questions(result: dict[str, Any]) -> list[ClarificationQuestionItem]:
    """Extract structured questions from LangGraph ``__interrupt__`` payload."""
    interrupts = result.get("__interrupt__") or []
    if not interrupts:
        return []
    payload = getattr(interrupts[0], "value", interrupts[0])
    if not isinstance(payload, dict):
        return []
    raw_questions = payload.get("questions") or []
    current_title = payload.get("current_job_title")
    current_loc = payload.get("current_location")
    used_ids: set[str] = set()
    return [
        _classify_question(str(q), idx, used_ids, current_title, current_loc)
        for idx, q in enumerate(raw_questions)
    ]


def _derive_session_status(result: dict[str, Any], interrupted: bool) -> SessionStatus:
    """Map LangGraph execution outcome to an API SessionStatus."""
    if interrupted:
        return "interrupted"
    exec_status = result.get("execution_status")
    if exec_status == "error":
        return "failed"
    if exec_status == "completed_insufficient_sample":
        return "completed_insufficient_sample"
    return "completed"


class InMemorySessionManager:
    """Manages LangGraph thread_id sessions in memory for local web execution.

    Limitation: sessions and MemorySaver checkpoints are stored in process memory
    and are cleared if the FastAPI server restarts.
    """

    def __init__(self, graph: Any = None) -> None:
        self._graph = graph or compiled_graph
        self._sessions: dict[str, SessionResponse] = {}
        self._lock = Lock()

    def _build_session_response(
        self,
        *,
        thread_id: str,
        request: ScoutStartRequest,
        created_at: datetime,
        result: dict[str, Any],
    ) -> SessionResponse:
        questions = _extract_interrupt_questions(result)
        interrupted = bool(questions)
        status = _derive_session_status(result, interrupted)

        return SessionResponse(
            thread_id=thread_id,
            status=status,
            execution_status=str(result.get("execution_status") or status),
            created_at=created_at,
            updated_at=datetime.now(timezone.utc),
            request=request,
            questions=questions,
            search_plan=result.get("search_plan"),
            unique_postings_count=int(result.get("unique_postings_count") or 0),
            total_retrieved=int(result.get("total_retrieved") or 0),
            search_attempts=int(result.get("search_attempts") or 0),
            market_brief=result.get("market_brief"),
            report_markdown=result.get("report_markdown"),
            report_json=result.get("report_json"),
            error_message=result.get("error_message"),
            search_errors=list(result.get("search_errors") or []),
            analysis_errors=list(result.get("analysis_errors") or []),
        )

    def start_session(self, payload: ScoutStartRequest) -> SessionResponse:
        """Create a unique thread_id and invoke the existing LangGraph workflow."""
        thread_id = f"scout-{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        original_request = f"{payload.job_title}, {payload.location}"

        initial_state = create_initial_state(
            original_request=original_request,
            job_title=payload.job_title,
            location=payload.location,
            seniority=payload.seniority,
            employment_type=payload.employment_type,
            work_mode=payload.work_mode,
            currency=payload.currency,
            target_postings=payload.target_postings,
        )
        config = {"configurable": {"thread_id": thread_id}}

        try:
            result = self._graph.invoke(initial_state, config=config)
            session = self._build_session_response(
                thread_id=thread_id,
                request=payload,
                created_at=now,
                result=result,
            )
        except Exception as exc:  # noqa: BLE001 - never expose internal tracebacks
            session = SessionResponse(
                thread_id=thread_id,
                status="failed",
                execution_status="error",
                created_at=now,
                updated_at=datetime.now(timezone.utc),
                request=payload,
                error_message=f"Agent execution failed ({exc.__class__.__name__}).",
            )

        with self._lock:
            self._sessions[thread_id] = session
        return session

    def resume_session(
        self,
        thread_id: str,
        payload: ScoutResumeRequest,
    ) -> SessionResponse:
        """Resume an interrupted LangGraph session on the exact same thread_id."""
        with self._lock:
            existing = self._sessions.get(thread_id)
        if existing is None:
            raise SessionNotFoundError(f"Unknown session thread_id: {thread_id}")
        if existing.status != "interrupted":
            raise SessionStateConflictError(
                f"Session '{thread_id}' is not waiting for clarification (status={existing.status})."
            )

        if isinstance(payload.answers, list):
            answers_dict = {item.id: item.answer for item in payload.answers}
        else:
            answers_dict = dict(payload.answers)

        missing_ids = [q.id for q in existing.questions if not answers_dict.get(q.id, "").strip()]
        if missing_ids:
            raise SessionStateConflictError(
                f"Missing required clarification answer(s) for: {', '.join(missing_ids)}"
            )

        config = {"configurable": {"thread_id": thread_id}}
        try:
            result = self._graph.invoke(Command(resume=answers_dict), config=config)
            updated = self._build_session_response(
                thread_id=thread_id,
                request=existing.request,
                created_at=existing.created_at,
                result=result,
            )
        except Exception as exc:  # noqa: BLE001 - safe runtime error
            updated = existing.model_copy(
                update={
                    "status": "failed",
                    "execution_status": "error",
                    "updated_at": datetime.now(timezone.utc),
                    "error_message": f"Failed to resume session ({exc.__class__.__name__}).",
                }
            )

        with self._lock:
            self._sessions[thread_id] = updated
        return updated

    def get_session(self, thread_id: str) -> SessionResponse:
        """Retrieve a session by thread_id."""
        with self._lock:
            session = self._sessions.get(thread_id)
        if session is None:
            raise SessionNotFoundError(f"Unknown session thread_id: {thread_id}")
        return session

    def list_sessions(self) -> list[SessionSummary]:
        """Return recent sessions ordered newest-first."""
        with self._lock:
            items = list(self._sessions.values())
        items.sort(key=lambda s: s.updated_at, reverse=True)
        return [
            SessionSummary(
                thread_id=s.thread_id,
                job_title=s.request.job_title,
                location=s.request.location,
                status=s.status,
                unique_postings_count=s.unique_postings_count,
                updated_at=s.updated_at,
            )
            for s in items[:20]
        ]
