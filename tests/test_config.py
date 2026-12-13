"""Tests for centralized configuration loading and validation."""

import pytest

from app.config import ConfigurationError, Settings, get_settings


def test_get_settings_does_not_crash_without_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Basic inspection should succeed even when optional API keys are unset."""
    monkeypatch.setattr("app.config.load_dotenv", lambda **kwargs: False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_MODEL", raising=False)

    settings = get_settings(env_file=None)

    assert settings.app_name == "Talent Market Scout Agent"
    assert settings.google_model == "gemini-2.5-flash"
    assert settings.google_api_key is None
    assert settings.adzuna_app_id is None
    assert settings.adzuna_app_key is None


def test_validate_gemini_raises_when_missing_key() -> None:
    """Gemini validation should fail clearly when GOOGLE_API_KEY is missing."""
    settings = Settings(google_api_key=None)

    with pytest.raises(ConfigurationError, match="GOOGLE_API_KEY"):
        settings.validate_gemini()


def test_validate_adzuna_raises_when_missing_credentials() -> None:
    """Adzuna validation should report missing credential variable names."""
    settings = Settings(adzuna_app_id=None, adzuna_app_key=None)

    with pytest.raises(ConfigurationError, match="ADZUNA_APP_ID, ADZUNA_APP_KEY"):
        settings.validate_adzuna()


def test_repr_and_status_summary_do_not_expose_secrets() -> None:
    """Secrets must not appear in repr() or status_summary()."""
    settings = Settings(
        google_api_key="super-secret-google-key",
        adzuna_app_id="secret-app-id",
        adzuna_app_key="secret-app-key",
    )

    rendered = repr(settings)
    summary = settings.status_summary()

    assert "super-secret-google-key" not in rendered
    assert "secret-app-id" not in rendered
    assert "secret-app-key" not in rendered
    assert summary["google_api_key_configured"] is True
    assert summary["adzuna_configured"] is True
