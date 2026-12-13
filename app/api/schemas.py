"""Pydantic request and response schemas for the FastAPI backend."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


SessionStatus = Literal[
    "interrupted",
    "completed",
    "completed_insufficient_sample",
    "failed",
]


class ScoutStartRequest(BaseModel):
    """Hiring request submitted from the React UI."""

    job_title: str = Field(..., min_length=1, max_length=120, description="Target role or job title.")
    location: str = Field(..., min_length=1, max_length=120, description="Target city or location.")
    seniority: str | None = Field(default=None, max_length=60)
    employment_type: str | None = Field(default=None, max_length=60)
    work_mode: str | None = Field(default=None, max_length=40)
    currency: str | None = Field(default="INR", max_length=10)
    target_postings: int = Field(default=15, ge=1, le=50)

    @field_validator("job_title", "location")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("seniority", "employment_type", "work_mode", "currency")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ClarificationQuestionItem(BaseModel):
    """Structured clarification question derived from LangGraph interrupt()."""

    id: str = Field(..., description="Target state key (e.g., job_title, location, seniority).")
    label: str = Field(..., description="Human-readable label for the question.")
    question: str = Field(..., description="Exact question text returned by interrupt().")
    current_value: str | None = Field(default=None)


class ClarificationAnswerItem(BaseModel):
    """Single answer submitted by the user for an interrupted session."""

    id: str = Field(..., min_length=1)
    answer: str = Field(..., min_length=1, max_length=300)

    @field_validator("answer")
    @classmethod
    def _strip_answer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Clarification answer cannot be blank.")
        return cleaned


class ScoutResumeRequest(BaseModel):
    """Payload to resume an interrupted LangGraph session via Command(resume=...)."""

    answers: list[ClarificationAnswerItem] | dict[str, str]

    @field_validator("answers")
    @classmethod
    def _validate_non_empty(
        cls, value: list[ClarificationAnswerItem] | dict[str, str]
    ) -> list[ClarificationAnswerItem] | dict[str, str]:
        if not value:
            raise ValueError("At least one clarification answer is required.")
        if isinstance(value, dict):
            cleaned = {k: str(v).strip() for k, v in value.items() if str(v).strip()}
            if not cleaned:
                raise ValueError("Clarification answers cannot be blank.")
            return cleaned
        return value


class SessionResponse(BaseModel):
    """Full session state returned to the React frontend."""

    thread_id: str
    status: SessionStatus
    execution_status: str
    created_at: datetime
    updated_at: datetime
    request: ScoutStartRequest
    questions: list[ClarificationQuestionItem] = Field(default_factory=list)
    search_plan: dict[str, Any] | None = None
    unique_postings_count: int = 0
    total_retrieved: int = 0
    search_attempts: int = 0
    market_brief: dict[str, Any] | None = None
    report_markdown: str | None = None
    report_json: str | None = None
    error_message: str | None = None
    search_errors: list[str] = Field(default_factory=list)
    analysis_errors: list[str] = Field(default_factory=list)


class SessionSummary(BaseModel):
    """Lightweight summary item for recent session navigation."""

    thread_id: str
    job_title: str
    location: str
    status: SessionStatus
    unique_postings_count: int
    updated_at: datetime


class HealthResponse(BaseModel):
    """Non-sensitive service health and credential readiness response."""

    status: Literal["ok"]
    app_name: str
    google_model: str
    google_api_key_configured: bool
    adzuna_configured: bool
