"""Unit tests for Adzuna API client, normalization, deduplication, and errors.

All tests use synthetic fixtures and mocked HTTP responses; no live API calls
or real credentials are used.
"""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
import requests

from app.config import ConfigurationError, Settings
from app.schemas import JobPosting
from app.tools import (
    AdzunaAuthError,
    AdzunaConnectionError,
    AdzunaRateLimitError,
    AdzunaResponseError,
    AdzunaServerError,
    AdzunaTimeoutError,
    AdzunaValidationError,
    deduplicate_job_postings,
    normalize_adzuna_job,
    search_jobs,
)


def _fake_settings() -> Settings:
    """Return synthetic settings for offline unit testing."""
    return Settings(
        adzuna_app_id="synthetic-app-id",
        adzuna_app_key="synthetic-app-key",
    )


def _mock_http_response(
    status_code: int = 200,
    json_payload: object | None = None,
    json_error: Exception | None = None,
) -> MagicMock:
    """Build a mock ``requests.Response`` object."""
    response = MagicMock()
    response.status_code = status_code
    if json_error is not None:
        response.json.side_effect = json_error
    else:
        response.json.return_value = json_payload
    return response


def test_search_jobs_normalizes_successful_synthetic_response() -> None:
    """Successful Adzuna response should normalize into JobSearchResult."""
    synthetic_payload = {
        "count": 42,
        "results": [
            {
                "id": 987654321,
                "title": "  Senior   Python Engineer ",
                "company": {"display_name": "Acme Tech India"},
                "location": {"display_name": "Bengaluru,  Karnataka"},
                "description": "Build\n  backend   services with Python.",
                "redirect_url": "https://www.adzuna.in/details/987654321",
                "created": "2026-12-01T10:30:00Z",
                "salary_min": 1800000,
                "salary_max": 2600000,
                "salary_is_predicted": "0",
                "contract_type": "permanent",
                "contract_time": "full_time",
                "category": {"label": "IT Jobs", "tag": "it-jobs"},
            }
        ],
    }
    mock_resp = _mock_http_response(200, synthetic_payload)

    with patch("app.tools.requests.get", return_value=mock_resp) as mock_get:
        result = search_jobs(
            "Senior Python Engineer",
            "Bengaluru",
            results_per_page=10,
            page=1,
            salary_min=1500000,
            salary_max=3000000,
            max_days_old=14,
            timeout_seconds=12.0,
            settings=_fake_settings(),
        )

    mock_get.assert_called_once()
    call_args, call_kwargs = mock_get.call_args
    assert call_args[0] == "https://api.adzuna.com/v1/api/jobs/in/search/1"
    assert call_kwargs["timeout"] == 12.0
    assert call_kwargs["params"] == {
        "app_id": "synthetic-app-id",
        "app_key": "synthetic-app-key",
        "results_per_page": 10,
        "what": "Senior Python Engineer",
        "where": "Bengaluru",
        "salary_min": 1500000,
        "salary_max": 3000000,
        "max_days_old": 14,
    }

    assert result.total_available == 42
    assert result.pages_fetched == 1
    assert result.raw_count == 1
    assert result.deduplicated_count == 1
    assert result.is_bounded_sample is True

    posting = result.postings[0]
    assert posting.job_id == "987654321"
    assert posting.title == "Senior Python Engineer"
    assert posting.company == "Acme Tech India"
    assert posting.location == "Bengaluru, Karnataka"
    assert posting.description == "Build backend services with Python."
    assert posting.redirect_url == "https://www.adzuna.in/details/987654321"
    assert posting.created_at == datetime(2026, 12, 1, 10, 30, tzinfo=timezone.utc)
    assert posting.salary_min == 1800000.0
    assert posting.salary_max == 2600000.0
    assert posting.salary_is_predicted is False
    assert posting.contract_type == "permanent"
    assert posting.contract_time == "full_time"
    assert posting.category == "IT Jobs"


def test_normalize_handles_missing_optional_fields_without_fabrication() -> None:
    """Missing optional fields must remain None rather than being invented."""
    raw = {
        "title": "Backend Developer",
        "company": {},
        "location": {"area": ["India", "Hyderabad"]},
        "description": "   ",
        "redirect_url": "",
        "created": "not-a-valid-date",
    }

    posting = normalize_adzuna_job(raw)

    assert posting.job_id is None
    assert posting.title == "Backend Developer"
    assert posting.company is None
    assert posting.location == "India, Hyderabad"
    assert posting.description is None
    assert posting.redirect_url is None
    assert posting.created_at is None
    assert posting.salary_min is None
    assert posting.salary_max is None
    assert posting.salary_is_predicted is None
    assert posting.contract_type is None
    assert posting.contract_time is None
    assert posting.category is None


def test_salary_normalization_handles_numeric_string_and_invalid_values() -> None:
    """Numeric salaries parse cleanly while invalid/negative values become None."""
    raw = {
        "id": "sal-1",
        "title": "Data Engineer",
        "salary_min": "1,250,000",
        "salary_max": "invalid",
        "salary_is_predicted": "1",
    }
    posting = normalize_adzuna_job(raw)
    assert posting.salary_min == 1250000.0
    assert posting.salary_max is None
    assert posting.salary_is_predicted is True

    negative_raw = {
        "id": "sal-2",
        "title": "Data Engineer",
        "salary_min": -5000,
        "salary_max": True,
    }
    neg_posting = normalize_adzuna_job(negative_raw)
    assert neg_posting.salary_min is None
    assert neg_posting.salary_max is None


def test_deduplicate_removes_duplicates_by_source_id() -> None:
    """Postings sharing the same source job_id should be deduplicated."""
    postings = [
        JobPosting(job_id="101", title="Python Dev", company="A", location="Pune"),
        JobPosting(job_id="101", title="Python Dev (Updated)", company="A", location="Pune"),
        JobPosting(job_id="102", title="Python Dev", company="A", location="Pune"),
    ]

    unique = deduplicate_job_postings(postings)
    assert [p.job_id for p in unique] == ["101", "102"]


def test_deduplicate_uses_fallback_fingerprint_and_avoids_false_merges() -> None:
    """Fallback fingerprint deduplicates matching (title, company, location) only."""
    postings = [
        JobPosting(title="Senior Python Dev!", company="Acme Corp", location="Bengaluru"),
        JobPosting(title="senior python dev", company="Acme Corp", location="Bengaluru"),
        JobPosting(title="Senior Python Dev", company="Beta Corp", location="Bengaluru"),
        # Missing company & location and no URL: must not merge unrelated records
        JobPosting(title="Python Dev"),
        JobPosting(title="Python Dev"),
    ]

    unique = deduplicate_job_postings(postings)
    assert len(unique) == 4
    assert [p.company for p in unique] == ["Acme Corp", "Beta Corp", None, None]


def test_search_jobs_handles_empty_results() -> None:
    """Empty Adzuna results should return an empty JobSearchResult cleanly."""
    mock_resp = _mock_http_response(200, {"count": 0, "results": []})

    with patch("app.tools.requests.get", return_value=mock_resp):
        result = search_jobs("Niche Role", "Jaipur", settings=_fake_settings())

    assert result.total_available == 0
    assert result.pages_fetched == 1
    assert result.raw_count == 0
    assert result.deduplicated_count == 0
    assert result.postings == []


def test_search_jobs_raises_on_missing_credentials() -> None:
    """Missing Adzuna credentials must raise ConfigurationError."""
    missing_settings = Settings(adzuna_app_id=None, adzuna_app_key=None)

    with pytest.raises(ConfigurationError, match="ADZUNA_APP_ID, ADZUNA_APP_KEY"):
        search_jobs("Python Developer", settings=missing_settings)


@pytest.mark.parametrize(
    ("status_code", "expected_exc"),
    [
        (401, AdzunaAuthError),
        (403, AdzunaAuthError),
        (400, AdzunaValidationError),
        (429, AdzunaRateLimitError),
        (500, AdzunaServerError),
        (503, AdzunaServerError),
    ],
)
def test_search_jobs_http_error_handling(
    status_code: int, expected_exc: type[Exception]
) -> None:
    """HTTP error codes must raise specific exceptions without leaking secrets."""
    mock_resp = _mock_http_response(status_code=status_code)

    with patch("app.tools.requests.get", return_value=mock_resp):
        with pytest.raises(expected_exc) as exc_info:
            search_jobs("Python Developer", settings=_fake_settings())

    assert "synthetic-app-id" not in str(exc_info.value)
    assert "synthetic-app-key" not in str(exc_info.value)


def test_search_jobs_handles_timeout_and_connection_errors() -> None:
    """Timeouts and connection errors must raise explicit Adzuna exceptions."""
    with patch(
        "app.tools.requests.get",
        side_effect=requests.Timeout("read timed out"),
    ):
        with pytest.raises(AdzunaTimeoutError):
            search_jobs("Python Developer", settings=_fake_settings())

    with patch(
        "app.tools.requests.get",
        side_effect=requests.ConnectionError("dns failure"),
    ):
        with pytest.raises(AdzunaConnectionError):
            search_jobs("Python Developer", settings=_fake_settings())


def test_search_jobs_handles_invalid_json_and_unexpected_structure() -> None:
    """Invalid JSON or missing 'results' list must raise AdzunaResponseError."""
    bad_json_resp = _mock_http_response(200, json_error=ValueError("invalid json"))
    with patch("app.tools.requests.get", return_value=bad_json_resp):
        with pytest.raises(AdzunaResponseError, match="invalid JSON"):
            search_jobs("Python Developer", settings=_fake_settings())

    bad_shape_resp = _mock_http_response(200, json_payload={"unexpected": True})
    with patch("app.tools.requests.get", return_value=bad_shape_resp):
        with pytest.raises(AdzunaResponseError, match="results"):
            search_jobs("Python Developer", settings=_fake_settings())


def test_search_jobs_bounded_pagination_and_validation() -> None:
    """Bounded pagination stops when results are exhausted and enforces limits."""
    page_1 = _mock_http_response(
        200,
        {
            "count": 3,
            "results": [
                {"id": "1", "title": "Role 1"},
                {"id": "2", "title": "Role 2"},
            ],
        },
    )
    page_2 = _mock_http_response(
        200,
        {
            "count": 3,
            "results": [
                {"id": "2", "title": "Role 2 Duplicate"},
            ],
        },
    )

    with patch("app.tools.requests.get", side_effect=[page_1, page_2]) as mock_get:
        result = search_jobs(
            "Python Developer",
            results_per_page=2,
            max_pages=3,
            settings=_fake_settings(),
        )

    assert mock_get.call_count == 2
    assert result.pages_fetched == 2
    assert result.raw_count == 3
    assert result.deduplicated_count == 2
    assert [p.job_id for p in result.postings] == ["1", "2"]

    with pytest.raises(AdzunaValidationError, match="max_pages"):
        search_jobs("Python Developer", max_pages=10, settings=_fake_settings())

    with pytest.raises(AdzunaValidationError, match="salary_min"):
        search_jobs(
            "Python Developer",
            salary_min=200,
            salary_max=100,
            settings=_fake_settings(),
        )

    with pytest.raises(AdzunaValidationError, match="job_title"):
        search_jobs("   ", settings=_fake_settings())
