"""
Module: config.py

Description:
    Typed application settings read from environment variables. Startup fails
    with a clear message when a required variable is missing or malformed.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Service configuration. Field names map to upper-case environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env", env_ignore_empty=True, extra="ignore", frozen=True
    )

    env: Literal["dev", "test", "staging", "production"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Vercel sets VERCEL=1. Forwarded client IP headers are trusted only there.
    vercel: bool = False

    supabase_url: HttpUrl
    supabase_service_role_key: SecretStr
    database_url: SecretStr
    google_maps_server_key: SecretStr
    upstash_redis_rest_url: HttpUrl
    upstash_redis_rest_token: SecretStr
    sentry_dsn: SecretStr | None = None
    routing_provider: Literal["google"] = "google"

    cors_allow_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    max_request_bytes: int = Field(default=100 * 1024, gt=0)

    db_pool_max_size: int = Field(default=5, ge=1, le=20)
    db_timeout_s: float = Field(default=5.0, gt=0)
    redis_timeout_s: float = Field(default=1.0, gt=0)

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Accept a comma-separated string, the natural form in an environment variable."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def supabase_base_url(self) -> str:
        """Supabase project URL without a trailing slash."""
        return str(self.supabase_url).rstrip("/")


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, reading the environment once.

    Raises:
        pydantic.ValidationError: If a required variable is missing or invalid.
    """
    return Settings()
