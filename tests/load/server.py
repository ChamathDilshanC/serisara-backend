"""
Module: server.py

Description:
    Runs the real application for load tests, with the local Supabase and Redis. Only
    Geoapify is replaced: a stub answers every request after a fixed delay.
        uv run python -m tests.load.server

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastapi import FastAPI

from app.api.resources import build_resources, open_resources, publish_resources
from app.core.config import Settings
from app.main import create_app
from tests.geoapify import AUTOCOMPLETE_URL, SUGGESTIONS, answer, geoapify_route

PORT = 8010
PROVIDER_DELAY_S = 0.3
# High enough that the limiter still runs its scripts but refuses nobody.
NO_LIMIT = 10_000_000


async def stub_geoapify(request: httpx.Request) -> httpx.Response:
    """Answer like Geoapify, without the network and without cost."""
    await asyncio.sleep(PROVIDER_DELAY_S)
    if str(request.url).startswith(AUTOCOMPLETE_URL):
        return httpx.Response(200, json=SUGGESTIONS)
    # About the size of a real line for a trip of 100 km.
    return answer(geoapify_route(115_000, 12_000, polyline5="_p~iF~ps|U_ulLnnqC" * 250))


def load_settings() -> Settings:
    """Return settings for the local services. Reads no .env file, so no real key is used."""
    limits = {
        name: NO_LIMIT
        for name in Settings.model_fields
        if name.startswith(("rate_limit_", "geoapify_credits_"))
    }
    return Settings(
        _env_file=None,
        env="dev",
        supabase_url="http://127.0.0.1:55321",
        supabase_service_role_key="unused",
        database_url="postgresql://postgres:postgres@127.0.0.1:55322/postgres",
        geoapify_api_key="unused",
        upstash_redis_rest_url="http://127.0.0.1:58079",
        upstash_redis_rest_token="local-development-token",
        upstash_emulator=True,
        sentry_dsn=None,
        **limits,
    )


def main() -> None:
    """Serve until interrupted."""
    settings = load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stub = httpx.AsyncClient(transport=httpx.MockTransport(stub_geoapify))
        async with open_resources(settings) as real, stub:
            publish_resources(app, build_resources(settings, stub, real.redis, real.db))
            yield

    app = create_app(settings)
    app.router.lifespan_context = lifespan
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)


if __name__ == "__main__":
    main()
