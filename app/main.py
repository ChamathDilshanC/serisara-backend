"""
Module: main.py

Description:
    Application factory and the ASGI entry point that Vercel detects.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.pages import account_deletion, landing, legal
from app.api.resources import lifespan
from app.api.v1 import discover, explore, health, me, offline, places, routes, trips, weather
from app.core.config import Settings, get_settings
from app.core.errors import PROBLEM_MEDIA_TYPE, register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import (
    REQUEST_ID_HEADER,
    BodySizeLimitMiddleware,
    RequestContextMiddleware,
)
from app.core.reporting import create_error_reporter
from app.core.security import TokenVerifier

API_VERSION = "0.1.0"
# Smaller answers fit into one network packet anyway.
_GZIP_MIN_BYTES = 1024
# Nearly the size of level 9 for much less CPU time.
_GZIP_LEVEL = 5
_ROUTERS = (
    health.router,
    routes.router,
    places.router,
    discover.router,
    explore.router,
    weather.router,
    trips.router,
    offline.router,
    me.router,
)


class SerisaraAPI(FastAPI):
    """FastAPI application whose schema labels errors as problem details."""

    def openapi(self) -> dict[str, Any]:
        """Return the OpenAPI document with the media type errors really use."""
        if self.openapi_schema is None:
            schema = super().openapi()
            for path in schema["paths"].values():
                for operation in path.values():
                    for response in operation["responses"].values():
                        content = response.get("content", {})
                        reference = content.get("application/json", {}).get("schema", {})
                        if reference.get("$ref", "").endswith("/Problem"):
                            content[PROBLEM_MEDIA_TYPE] = content.pop("application/json")
            self.openapi_schema = schema
        return self.openapi_schema


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    Args:
        settings: Configuration to use instead of the environment, for tests.

    Raises:
        pydantic.ValidationError: If required configuration is missing.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    app = SerisaraAPI(
        title="Serisara API",
        version=API_VERSION,
        description="Multi-stop trip planning for Sri Lanka.",
        lifespan=lifespan,
        # Without the document, FastAPI serves neither /docs nor /redoc.
        openapi_url="/openapi.json" if settings.are_api_docs_public else None,
    )
    app.state.settings = settings
    app.state.token_verifier = TokenVerifier(settings.supabase_base_url)
    register_error_handlers(app)
    # The middleware added last runs first.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)
    if settings.cors_allow_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allow_origins,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "If-None-Match",
                REQUEST_ID_HEADER,
            ],
            expose_headers=[
                REQUEST_ID_HEADER,
                "RateLimit-Limit",
                "RateLimit-Remaining",
                "RateLimit-Reset",
                "Retry-After",
                "ETag",
                "Location",
                "Idempotency-Replayed",
            ],
        )
    app.add_middleware(GZipMiddleware, minimum_size=_GZIP_MIN_BYTES, compresslevel=_GZIP_LEVEL)
    app.add_middleware(RequestContextMiddleware, report=create_error_reporter(settings))
    for router in _ROUTERS:
        app.include_router(router, prefix="/v1")
    app.include_router(landing.router)
    app.include_router(account_deletion.router)
    app.include_router(legal.router)
    return app


app = create_app()
