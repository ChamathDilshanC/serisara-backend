"""
Module: config.py

Description:
    Typed application settings read from environment variables. Startup fails
    with a clear message when a required variable is missing or malformed.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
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
    # Whether anyone may read /docs, /redoc and /openapi.json. Empty: not in production.
    api_docs: bool | None = None

    supabase_url: HttpUrl
    supabase_service_role_key: SecretStr
    database_url: SecretStr
    geoapify_api_key: SecretStr
    upstash_redis_rest_url: HttpUrl
    upstash_redis_rest_token: SecretStr
    # True only for the local Redis in compose.yaml.
    upstash_emulator: bool = False
    sentry_dsn: SecretStr | None = None
    # Sent to MET Norway with every request, as its terms require. Without it there is no
    # weather. Secret, because it is an address of a person.
    met_norway_contact: SecretStr | None = None

    cors_allow_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    max_request_bytes: int = Field(default=100 * 1024, gt=0)

    db_pool_max_size: int = Field(default=5, ge=1, le=20)
    db_timeout_s: float = Field(default=5.0, gt=0)
    redis_timeout_s: float = Field(default=1.0, gt=0)

    rate_limit_routes_per_minute: int = Field(default=30, gt=0)
    rate_limit_autocomplete_per_minute: int = Field(default=120, gt=0)
    rate_limit_place_details_per_minute: int = Field(default=60, gt=0)
    rate_limit_discover_per_minute: int = Field(default=120, gt=0)
    rate_limit_discover_anonymous_per_minute: int = Field(default=60, gt=0)
    rate_limit_explore_per_minute: int = Field(default=20, gt=0)
    rate_limit_weather_per_minute: int = Field(default=60, gt=0)
    rate_limit_weather_summaries_per_minute: int = Field(default=30, gt=0)
    rate_limit_writes_per_minute: int = Field(default=60, gt=0)
    rate_limit_deletion_codes_per_hour: int = Field(default=3, gt=0)
    rate_limit_deletions_per_hour: int = Field(default=5, gt=0)
    rate_limit_deletion_web_per_hour: int = Field(default=10, gt=0)
    rate_limit_global_per_minute: int = Field(default=2000, gt=0)

    # The free plan of Geoapify has 3,000 credits a day. The rest is a reserve for retries and
    # for calls made outside this service.
    geoapify_credits_per_day: int = Field(default=2700, gt=0)
    geoapify_credits_per_user_per_day: int = Field(default=150, gt=0)

    # MET Norway allows 20. Two windows can meet, so half of it is safe.
    met_norway_requests_per_second: int = Field(default=10, gt=0, le=10)

    # Seconds. Zero turns a cache off.
    cache_ttl_nearby_s: int = Field(default=600, ge=0)
    cache_ttl_suggestions_s: int = Field(default=7 * 86_400, ge=0)
    cache_ttl_place_details_s: int = Field(default=30 * 86_400, ge=0)
    cache_ttl_explore_s: int = Field(default=30 * 86_400, ge=0)
    cache_ttl_routes_s: int = Field(default=86_400, ge=0)
    # MET Norway asks for 3 hours between two requests for a place outside northern Europe.
    # The second value is how old a forecast may get while no newer one can be fetched.
    cache_ttl_weather_s: int = Field(default=3 * 3_600, ge=3 * 3_600)
    cache_max_age_weather_s: int = Field(default=12 * 3_600, ge=3 * 3_600)

    # Suggestions below this confidence are left out. Zero shows all of them. Sinhala has its own
    # value, because Geoapify gives wrong Sinhala results up to 0.95; see docs/PERFORMANCE.md.
    suggestion_min_confidence: float = Field(default=0.5, ge=0, le=1)
    suggestion_min_confidence_sinhala: float = Field(default=1, ge=0, le=1)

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
    def are_api_docs_public(self) -> bool:
        """Whether the API documentation is served. An explicit setting wins."""
        return self.env != "production" if self.api_docs is None else self.api_docs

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
