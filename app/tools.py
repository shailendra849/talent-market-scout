"""Adzuna Jobs API client, normalization, deduplication, and LangChain tool."""

from collections.abc import Sequence
from datetime import datetime
import logging
import re
from typing import Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field
import requests

from app.config import ConfigurationError, Settings, get_settings
from app.schemas import JobPosting, JobSearchResult

logger = logging.getLogger(__name__)

ADZUNA_INDIA_SEARCH_URL = "https://api.adzuna.com/v1/api/jobs/in/search/{page}"
MAX_RESULTS_PER_PAGE = 50
MAX_PAGES_PER_SEARCH = 5
DEFAULT_TIMEOUT_SECONDS = 15.0

_WHITESPACE_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")


class AdzunaAPIError(Exception):
    """Base exception for Adzuna Jobs API failures."""


class AdzunaValidationError(AdzunaAPIError):
    """Raised when search parameters fail client-side or API validation."""


class AdzunaAuthError(AdzunaAPIError):
    """Raised on HTTP 401/403 authentication or authorization failures."""


class AdzunaRateLimitError(AdzunaAPIError):
    """Raised on HTTP 429 rate-limit responses from Adzuna."""


class AdzunaServerError(AdzunaAPIError):
    """Raised on HTTP 5xx server errors from Adzuna."""


class AdzunaTimeoutError(AdzunaAPIError):
    """Raised when an Adzuna API request times out."""


class AdzunaConnectionError(AdzunaAPIError):
    """Raised on network or transport failures when contacting Adzuna."""


class AdzunaResponseError(AdzunaAPIError):
    """Raised when Adzuna returns invalid JSON or an unexpected payload shape."""


def _clean_text(value: Any) -> str | None:
    """Normalize a string value by collapsing whitespace; return None if blank."""
    if value is None:
        return None
    text = _WHITESPACE_RE.sub(" ", str(value)).strip()
    return text or None


def _parse_optional_float(value: Any) -> float | None:
    """Parse a numeric salary value without fabricating missing figures."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        numeric = float(value)
        return numeric if numeric >= 0 else None
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            numeric = float(cleaned)
        except ValueError:
            return None
        return numeric if numeric >= 0 else None
    return None


def _parse_optional_bool(value: Any) -> bool | None:
    """Parse Adzuna boolean/flag values such as ``True``, ``1``, or ``'1'``."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value in (0, 1):
            return bool(value)
        return None
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return None


def _parse_optional_datetime(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp string; return None when missing or invalid."""
    text = _clean_text(value)
    if not text:
        return None
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _extract_company(raw: dict[str, Any]) -> str | None:
    """Extract normalized company name from Adzuna's nested company object."""
    company_obj = raw.get("company")
    if isinstance(company_obj, dict):
        return _clean_text(company_obj.get("display_name"))
    if isinstance(company_obj, str):
        return _clean_text(company_obj)
    return None


def _extract_location(raw: dict[str, Any]) -> str | None:
    """Extract and normalize location from ``display_name`` or ``area`` list."""
    location_obj = raw.get("location")
    if isinstance(location_obj, dict):
        display_name = _clean_text(location_obj.get("display_name"))
        if display_name:
            parts = [part.strip() for part in display_name.split(",") if part.strip()]
            return ", ".join(parts) if parts else display_name

        area = location_obj.get("area")
        if isinstance(area, list):
            parts = [
                cleaned
                for item in area
                if (cleaned := _clean_text(item)) is not None
            ]
            if parts:
                return ", ".join(parts)
        return None

    if isinstance(location_obj, str):
        return _clean_text(location_obj)
    return None


def _extract_category(raw: dict[str, Any]) -> str | None:
    """Extract normalized category label or tag from Adzuna payload."""
    category_obj = raw.get("category")
    if isinstance(category_obj, dict):
        return _clean_text(category_obj.get("label")) or _clean_text(
            category_obj.get("tag")
        )
    if isinstance(category_obj, str):
        return _clean_text(category_obj)
    return None


def normalize_adzuna_job(raw: dict[str, Any]) -> JobPosting:
    """Normalize a single raw Adzuna job record into a ``JobPosting`` model.

    Missing company names, salaries, descriptions, locations, and URLs are
    represented as ``None`` rather than invented.
    """
    if not isinstance(raw, dict):
        raise AdzunaResponseError("Expected each job record to be a JSON object.")

    raw_id = raw.get("id")
    job_id = _clean_text(raw_id) if raw_id is not None else None
    title = _clean_text(raw.get("title")) or "Untitled Role"

    return JobPosting(
        job_id=job_id,
        title=title,
        company=_extract_company(raw),
        location=_extract_location(raw),
        description=_clean_text(raw.get("description")),
        redirect_url=_clean_text(raw.get("redirect_url")),
        created_at=_parse_optional_datetime(raw.get("created")),
        salary_min=_parse_optional_float(raw.get("salary_min")),
        salary_max=_parse_optional_float(raw.get("salary_max")),
        salary_is_predicted=_parse_optional_bool(raw.get("salary_is_predicted")),
        contract_type=_clean_text(raw.get("contract_type")),
        contract_time=_clean_text(raw.get("contract_time")),
        category=_extract_category(raw),
    )


def _normalize_fingerprint_part(value: str | None) -> str:
    """Normalize text for fallback deduplication fingerprinting."""
    if not value:
        return ""
    lowered = _NON_ALNUM_RE.sub(" ", value.lower())
    return _WHITESPACE_RE.sub(" ", lowered).strip()


def deduplicate_job_postings(postings: Sequence[JobPosting]) -> list[JobPosting]:
    """Remove duplicate job postings while avoiding false-positive merges.

    Priority:
    1. Source ``job_id`` when available.
    2. Normalized ``(title, company, location)`` fingerprint when at least one
       of ``company`` or ``location`` is present.
    3. When ``job_id``, ``company``, and ``location`` are all missing, fall back
       to ``redirect_url`` if present; otherwise keep the record distinct so
       unrelated jobs sharing only a generic title are not merged.
    """
    seen_keys: set[tuple[str, ...]] = set()
    unique_postings: list[JobPosting] = []

    for index, posting in enumerate(postings):
        if posting.job_id:
            key: tuple[str, ...] = ("id", posting.job_id.strip().lower())
        else:
            norm_title = _normalize_fingerprint_part(posting.title)
            norm_company = _normalize_fingerprint_part(posting.company)
            norm_location = _normalize_fingerprint_part(posting.location)
            if norm_company or norm_location:
                key = ("fp", norm_title, norm_company, norm_location)
            elif posting.redirect_url:
                key = ("url", norm_title, posting.redirect_url.strip().lower())
            else:
                key = ("distinct", str(index))

        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique_postings.append(posting)

    return unique_postings


def _validate_search_inputs(
    job_title: str,
    results_per_page: int,
    page: int,
    max_pages: int,
    salary_min: float | None,
    salary_max: float | None,
    max_days_old: int | None,
    timeout_seconds: float,
) -> str:
    """Validate search parameters and return the cleaned job title query."""
    cleaned_title = _clean_text(job_title)
    if not cleaned_title:
        raise AdzunaValidationError("job_title must be a non-empty string.")
    if not 1 <= results_per_page <= MAX_RESULTS_PER_PAGE:
        raise AdzunaValidationError(
            f"results_per_page must be between 1 and {MAX_RESULTS_PER_PAGE}."
        )
    if page < 1:
        raise AdzunaValidationError("page must be >= 1.")
    if not 1 <= max_pages <= MAX_PAGES_PER_SEARCH:
        raise AdzunaValidationError(
            f"max_pages must be between 1 and {MAX_PAGES_PER_SEARCH}."
        )
    if salary_min is not None and salary_min < 0:
        raise AdzunaValidationError("salary_min must be >= 0.")
    if salary_max is not None and salary_max < 0:
        raise AdzunaValidationError("salary_max must be >= 0.")
    if (
        salary_min is not None
        and salary_max is not None
        and salary_min > salary_max
    ):
        raise AdzunaValidationError("salary_min cannot exceed salary_max.")
    if max_days_old is not None and max_days_old < 1:
        raise AdzunaValidationError("max_days_old must be >= 1.")
    if timeout_seconds <= 0:
        raise AdzunaValidationError("timeout_seconds must be > 0.")
    return cleaned_title


def _handle_http_error(status_code: int) -> None:
    """Raise a descriptive exception for non-2xx HTTP responses without leaking secrets."""
    if status_code in (401, 403):
        raise AdzunaAuthError(
            f"Adzuna API authentication failed (HTTP {status_code}). "
            "Verify ADZUNA_APP_ID and ADZUNA_APP_KEY."
        )
    if status_code == 429:
        raise AdzunaRateLimitError(
            "Adzuna API rate limit exceeded (HTTP 429). Retry after backing off."
        )
    if 400 <= status_code < 500:
        raise AdzunaValidationError(
            f"Adzuna API rejected the search request (HTTP {status_code})."
        )
    if status_code >= 500:
        raise AdzunaServerError(
            f"Adzuna API encountered a server error (HTTP {status_code})."
        )
    raise AdzunaAPIError(f"Unexpected HTTP status {status_code} from Adzuna API.")


def _fetch_adzuna_page(
    *,
    page: int,
    params: dict[str, Any],
    timeout_seconds: float,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Execute a single bounded GET request against the Adzuna India endpoint."""
    url = ADZUNA_INDIA_SEARCH_URL.format(page=page)
    requester = session.get if session is not None else requests.get

    logger.info(
        "Requesting Adzuna India jobs page=%s results_per_page=%s",
        page,
        params.get("results_per_page"),
    )

    try:
        response = requester(url, params=params, timeout=timeout_seconds)
    except requests.Timeout as exc:
        raise AdzunaTimeoutError(
            f"Adzuna API request timed out after {timeout_seconds}s on page {page}."
        ) from exc
    except requests.ConnectionError as exc:
        raise AdzunaConnectionError(
            "Failed to connect to the Adzuna API."
        ) from exc
    except requests.RequestException as exc:
        raise AdzunaConnectionError(
            f"Transport error while calling Adzuna API: {exc.__class__.__name__}."
        ) from exc

    if not 200 <= response.status_code < 300:
        _handle_http_error(response.status_code)

    try:
        payload = response.json()
    except ValueError as exc:
        raise AdzunaResponseError(
            f"Adzuna API returned invalid JSON on page {page}."
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise AdzunaResponseError(
            "Adzuna API response is missing the expected 'results' list."
        )
    return payload


def search_jobs(
    job_title: str,
    location: str | None = None,
    *,
    results_per_page: int = 20,
    page: int = 1,
    max_pages: int = 1,
    salary_min: float | None = None,
    salary_max: float | None = None,
    max_days_old: int | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    settings: Settings | None = None,
    session: requests.Session | None = None,
) -> JobSearchResult:
    """Search the Adzuna India Jobs API and return normalized, deduplicated postings.

    Uses bounded pagination (``max_pages`` capped at ``MAX_PAGES_PER_SEARCH``) and
    raises explicit exceptions on credential, network, HTTP, or payload errors.
    """
    cleaned_title = _validate_search_inputs(
        job_title=job_title,
        results_per_page=results_per_page,
        page=page,
        max_pages=max_pages,
        salary_min=salary_min,
        salary_max=salary_max,
        max_days_old=max_days_old,
        timeout_seconds=timeout_seconds,
    )
    cleaned_location = _clean_text(location)

    active_settings = settings or get_settings()
    active_settings.validate_adzuna()

    base_params: dict[str, Any] = {
        "app_id": active_settings.adzuna_app_id,
        "app_key": active_settings.adzuna_app_key,
        "results_per_page": results_per_page,
        "what": cleaned_title,
    }
    if cleaned_location:
        base_params["where"] = cleaned_location
    if salary_min is not None:
        base_params["salary_min"] = int(salary_min)
    if salary_max is not None:
        base_params["salary_max"] = int(salary_max)
    if max_days_old is not None:
        base_params["max_days_old"] = max_days_old

    raw_postings: list[JobPosting] = []
    total_available: int | None = None
    pages_fetched = 0

    for current_page in range(page, page + max_pages):
        payload = _fetch_adzuna_page(
            page=current_page,
            params=base_params,
            timeout_seconds=timeout_seconds,
            session=session,
        )
        pages_fetched += 1

        if total_available is None and isinstance(payload.get("count"), int):
            total_available = max(0, payload["count"])

        page_results = payload["results"]
        if not page_results:
            break

        for record in page_results:
            raw_postings.append(normalize_adzuna_job(record))

        if len(page_results) < results_per_page:
            break

    deduplicated = deduplicate_job_postings(raw_postings)
    return JobSearchResult(
        query=cleaned_title,
        location=cleaned_location,
        page=page,
        pages_fetched=pages_fetched,
        results_per_page=results_per_page,
        total_available=total_available,
        raw_count=len(raw_postings),
        deduplicated_count=len(deduplicated),
        postings=deduplicated,
        is_bounded_sample=True,
    )


class AdzunaJobSearchInput(BaseModel):
    """Input schema for the LangChain Adzuna job search tool."""

    job_title: str = Field(..., description="Target job title or search query.")
    location: str | None = Field(
        default=None,
        description="Optional city or region filter in India (e.g., 'Bangalore').",
    )
    results_per_page: int = Field(
        default=20,
        ge=1,
        le=MAX_RESULTS_PER_PAGE,
        description="Number of job postings to retrieve per page (1-50).",
    )
    page: int = Field(
        default=1,
        ge=1,
        description="1-indexed page number to retrieve.",
    )
    salary_min: float | None = Field(
        default=None,
        ge=0,
        description="Optional minimum annual salary filter.",
    )
    salary_max: float | None = Field(
        default=None,
        ge=0,
        description="Optional maximum annual salary filter.",
    )
    max_days_old: int | None = Field(
        default=None,
        ge=1,
        description="Optional freshness filter restricting postings to the last N days.",
    )


@tool("adzuna_job_search", args_schema=AdzunaJobSearchInput)
def adzuna_job_search(
    job_title: str,
    location: str | None = None,
    results_per_page: int = 20,
    page: int = 1,
    salary_min: float | None = None,
    salary_max: float | None = None,
    max_days_old: int | None = None,
) -> dict[str, Any]:
    """Search live India job postings on Adzuna and return normalized results.

    Wraps ``search_jobs()`` with bounded pagination and returns a JSON-serializable
    dictionary containing normalized ``postings`` (preserving source IDs) or a
    structured ``error`` payload if the API call fails.
    """
    try:
        result = search_jobs(
            job_title=job_title,
            location=location,
            results_per_page=results_per_page,
            page=page,
            max_pages=1,
            salary_min=salary_min,
            salary_max=salary_max,
            max_days_old=max_days_old,
        )
        return result.model_dump(mode="json")
    except (ConfigurationError, AdzunaAPIError) as exc:
        logger.warning(
            "Adzuna tool search failed (%s): %s",
            exc.__class__.__name__,
            exc,
        )
        return {
            "query": job_title,
            "location": location,
            "error": str(exc),
            "error_type": exc.__class__.__name__,
            "postings": [],
        }
