"""FastAPI route definitions for Talent Market Scout."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.schemas import (
    HealthResponse,
    ScoutResumeRequest,
    ScoutStartRequest,
    SessionResponse,
    SessionSummary,
)
from app.api.session_manager import (
    InMemorySessionManager,
    SessionNotFoundError,
    SessionStateConflictError,
)
from app.config import get_settings

router = APIRouter(prefix="/api", tags=["talent-market-scout"])


def get_session_manager(request: Request) -> InMemorySessionManager:
    """Resolve the application-scoped InMemorySessionManager."""
    return request.app.state.session_manager


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return non-sensitive backend health and credential configuration flags."""
    summary = get_settings().status_summary()
    return HealthResponse(
        status="ok",
        app_name=str(summary["app_name"]),
        google_model=str(summary["google_model"]),
        google_api_key_configured=bool(summary["google_api_key_configured"]),
        adzuna_configured=bool(summary["adzuna_configured"]),
    )


@router.post("/sessions", response_model=SessionResponse)
def create_session(
    payload: ScoutStartRequest,
    manager: InMemorySessionManager = Depends(get_session_manager),
) -> SessionResponse:
    """Start a new LangGraph scouting session."""
    return manager.start_session(payload)


@router.get("/sessions", response_model=list[SessionSummary])
def list_sessions(
    manager: InMemorySessionManager = Depends(get_session_manager),
) -> list[SessionSummary]:
    """List recent in-memory scouting sessions."""
    return manager.list_sessions()


@router.get("/sessions/{thread_id}", response_model=SessionResponse)
def get_session(
    thread_id: str,
    manager: InMemorySessionManager = Depends(get_session_manager),
) -> SessionResponse:
    """Get current state, clarification questions, or report for a session."""
    try:
        return manager.get_session(thread_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions/{thread_id}/resume", response_model=SessionResponse)
def resume_session(
    thread_id: str,
    payload: ScoutResumeRequest,
    manager: InMemorySessionManager = Depends(get_session_manager),
) -> SessionResponse:
    """Resume an interrupted session via LangGraph Command(resume=...)."""
    try:
        return manager.resume_session(thread_id, payload)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SessionStateConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/sessions/{thread_id}/download/json")
def download_json_report(
    thread_id: str,
    manager: InMemorySessionManager = Depends(get_session_manager),
) -> Response:
    """Download the generated JSON report for a completed session."""
    try:
        session = manager.get_session(thread_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not session.report_json:
        raise HTTPException(
            status_code=409,
            detail="JSON report is not available for this session yet.",
        )

    return Response(
        content=session.report_json,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="talent-market-brief-{thread_id}.json"'
        },
    )


@router.get("/sessions/{thread_id}/download/markdown")
def download_markdown_report(
    thread_id: str,
    manager: InMemorySessionManager = Depends(get_session_manager),
) -> Response:
    """Download the generated Markdown report for a completed session."""
    try:
        session = manager.get_session(thread_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not session.report_markdown:
        raise HTTPException(
            status_code=409,
            detail="Markdown report is not available for this session yet.",
        )

    return Response(
        content=session.report_markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="talent-market-brief-{thread_id}.md"'
        },
    )
