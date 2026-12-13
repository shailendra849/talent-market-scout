"""Centralized configuration management for Talent Market Scout Agent."""

from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import load_dotenv


class ConfigurationError(Exception):
    """Raised when required configuration for a service is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables.

    Secret fields use ``repr=False`` to prevent accidental exposure in logs or
    tracebacks. Service-specific validation is deferred until the relevant
    service is initialized.
    """

    app_name: str = "Talent Market Scout Agent"
    google_model: str = "gemini-2.5-flash"
    google_api_key: str | None = field(default=None, repr=False)
    adzuna_app_id: str | None = field(default=None, repr=False)
    adzuna_app_key: str | None = field(default=None, repr=False)

    def validate_gemini(self) -> None:
        """Validate that Gemini API credentials are configured."""
        if not self.google_api_key:
            raise ConfigurationError(
                "GOOGLE_API_KEY is required to initialize the Gemini service."
            )

    def validate_adzuna(self) -> None:
        """Validate that Adzuna API credentials are configured."""
        missing: list[str] = []
        if not self.adzuna_app_id:
            missing.append("ADZUNA_APP_ID")
        if not self.adzuna_app_key:
            missing.append("ADZUNA_APP_KEY")
        if missing:
            raise ConfigurationError(
                f"Missing required Adzuna configuration: {', '.join(missing)}."
            )

    def status_summary(self) -> dict[str, str | bool]:
        """Return non-sensitive configuration status for diagnostics."""
        return {
            "app_name": self.app_name,
            "google_model": self.google_model,
            "google_api_key_configured": bool(self.google_api_key),
            "adzuna_configured": bool(self.adzuna_app_id and self.adzuna_app_key),
        }


def _read_optional_env(name: str) -> str | None:
    """Read an environment variable and treat blank values as unset."""
    value = os.getenv(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def get_settings(env_file: str | Path | None = None) -> Settings:
    """Load environment variables and return a ``Settings`` instance.

    Args:
        env_file: Optional path to a ``.env`` file. When omitted, ``python-dotenv``
            searches from the current working directory upwards.
    """
    load_dotenv(dotenv_path=env_file, override=False)

    return Settings(
        google_model=_read_optional_env("GOOGLE_MODEL") or "gemini-2.5-flash",
        google_api_key=_read_optional_env("GOOGLE_API_KEY"),
        adzuna_app_id=_read_optional_env("ADZUNA_APP_ID"),
        adzuna_app_key=_read_optional_env("ADZUNA_APP_KEY"),
    )
