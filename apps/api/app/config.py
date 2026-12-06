"""Application settings, read from environment variables (and a local .env in development)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    secret_key: str = "dev-only-secret"  # noqa: S105 - overridden in every real environment

    database_url: str = "postgresql+psycopg://bhma:bhma@localhost:5440/bhma"
    test_database_url: str = "postgresql+psycopg://bhma:bhma@localhost:5440/bhma_test"

    # Origins and cookies (ADR-005)
    app_origin: str = "http://localhost:3000"
    api_origin: str = "http://localhost:5050"
    cookie_domain: str | None = None
    cookie_secure: bool = True

    # Tokens
    jwt_secret_key: str = "dev-only-jwt-secret-change-me-32bytes!"  # noqa: S105
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    # Rate limiting (memory storage: single instance — revisit in Phase 11)
    ratelimit_enabled: bool = True
    login_rate_limit: str = "10 per minute;50 per hour"

    # File storage (ADR-004, ADR-016). Mock writes under ``storage_dir`` (dev/test only).
    storage_provider: Literal["mock", "supabase"] = "mock"
    storage_dir: str = "var/storage"
    supabase_url: str | None = None
    supabase_service_key: str | None = None
    supabase_bucket: str = "private"
    signed_url_seconds: int = 600

    # Register photo extraction (ADR-016, ADR-017)
    extraction_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"

    # Job runner (ADR-006): the external cron sends this in X-Cron-Secret. Unset = tick disabled.
    cron_secret: str | None = None
    cron_time_budget_seconds: int = 20

    @property
    def effective_database_url(self) -> str:
        return self.test_database_url if self.app_env == "test" else self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
