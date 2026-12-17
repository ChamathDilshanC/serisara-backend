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
from typing import Annotated, Literal, Self

from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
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
    # True only for the local Redis in compose.yaml.
    upstash_emulator: bool = False
    sentry_dsn: SecretStr | None = None
    routing_provider: Literal["google"] = "google"

    cors_allow_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    max_request_bytes: int = Field(default=100 * 1024, gt=0)

    db_pool_max_size: int = Field(default=5, ge=1, le=20)
    db_timeout_s: float = Field(default=5.0, gt=0)
    redis_timeout_s: float = Field(default=1.0, gt=0)

    rate_limit_routes_per_minute: int = Field(default=30, gt=0)
    rate_limit_routes_per_day: int = Field(default=30, gt=0)
    rate_limit_autocomplete_per_minute: int = Field(default=120, gt=0)
    rate_limit_autocomplete_per_day: int = Field(default=150, gt=0)
    rate_limit_place_details_per_minute: int = Field(default=60, gt=0)
    rate_limit_place_details_per_day: int = Field(default=30, gt=0)
    rate_limit_discover_per_minute: int = Field(default=120, gt=0)
    rate_limit_discover_anonymous_per_minute: int = Field(default=60, gt=0)
    rate_limit_writes_per_minute: int = Field(default=60, gt=0)
    rate_limit_deletion_codes_per_hour: int = Field(default=3, gt=0)
    rate_limit_deletions_per_hour: int = Field(default=5, gt=0)
    rate_limit_deletion_web_per_hour: int = Field(default=10, gt=0)
    rate_limit_global_per_minute: int = Field(default=2000, gt=0)

    # Seconds. Zero turns the cache off. It holds our own curated places only.
    cache_ttl_nearby_s: int = Field(default=600, ge=0)

    # Departures later than this get the cheaper request without live traffic.
    traffic_window_hours: float = Field(default=3, ge=0)
    # Longer trips (straight line) use Google's slower but more accurate traffic mode.
    traffic_optimal_min_km: float = Field(default=100, ge=0)
    # Google bills a matrix per origin-destination pair.
    matrix_max_elements: int = Field(default=25, ge=1, le=100)

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Accept a comma-separated string, the natural form in an environment variable."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _refuse_emulator_when_hosted(self) -> Self:
        if self.upstash_emulator and self.env in {"staging", "production"}:
            raise ValueError("upstash_emulator is for local development only")
        return self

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
