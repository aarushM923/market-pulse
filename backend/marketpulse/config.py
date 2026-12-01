"""Settings loaded from the .env file in the repo root (or real environment variables).

pydantic-settings reads each field from an environment variable with the same name
(case-insensitive), so FRED_API_KEY in .env fills `fred_api_key` here.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/marketpulse/config.py -> parents[2] is the repo root.
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
REPORTS_DIR = REPO_ROOT / "reports"
DOCS_DIR = REPO_ROOT / "docs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://marketpulse:marketpulse@localhost:5432/marketpulse"

    # SecretStr hides the value when printed or logged: str(key) shows '**********'.
    fred_api_key: SecretStr | None = None

    llm_provider: str = "auto"  # auto, openai, anthropic or fake
    llm_model: str | None = None
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    contact_email: str | None = None

    alert_channel: str = "console"  # console, smtp or resend
    alert_email_to: str | None = None
    alert_email_from: str | None = None
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    resend_api_key: SecretStr | None = None

    dashboard_url: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    """Read settings once and reuse them (lru_cache remembers the first result)."""
    return Settings()
