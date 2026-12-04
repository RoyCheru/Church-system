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

    app_origin: str = "http://localhost:3000"
    api_origin: str = "http://localhost:5000"
    cookie_domain: str | None = None

    @property
    def effective_database_url(self) -> str:
        return self.test_database_url if self.app_env == "test" else self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
