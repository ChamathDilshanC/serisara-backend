"""
Module: smoke_google.py

Description:
    Sends three real, billed requests to Google to prove that the server key, the field
    masks and the response models still fit. Run it by hand only; CI never does:
    uv run python -m scripts.smoke_google

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import os
import sys
import uuid

import httpx
from pydantic import SecretStr

from app.core.cache import Cache
from app.core.config import Settings
from app.core.redis import RedisGuard, create_redis
from app.schemas.routes import ComputeRoutesRequest
from app.services.google import GoogleClient
from app.services.places import PlacesService
from app.services.routing.google_routes import GoogleRoutesProvider
from app.services.routing.service import RoutingService
from app.services.usage import UsageRecorder


async def main(key: str) -> None:
    """Request one route, one autocomplete and one place."""
    # Nothing listens on these addresses: without a cache, every call reaches Google.
    settings = Settings(
        _env_file=None,
        supabase_url="https://unused.invalid",
        supabase_service_role_key="unused",
        database_url="postgresql://unused@127.0.0.1:1/unused",
        google_maps_server_key=key,
        upstash_redis_rest_url="http://127.0.0.1:1",
        upstash_redis_rest_token="unused",  # noqa: S106  # placeholder
    )
    usage = UsageRecorder(uuid.uuid4(), "smoke")
    redis = create_redis(settings)
    cache = Cache(RedisGuard(redis, settings.redis_timeout_s))
    async with httpx.AsyncClient() as http:
        client = GoogleClient(http, SecretStr(key))
        routing = RoutingService(GoogleRoutesProvider(client), cache, settings)
        request = ComputeRoutesRequest.model_validate(
            {
                "origin": {"lat": 6.9271, "lng": 79.8612},
                "destination": {"lat": 7.2906, "lng": 80.6337},
            }
        )
        routes = await routing.compute(request, usage)
        places = PlacesService(client, cache, settings)
        session = str(uuid.uuid4())
        found = await places.autocomplete(
            "Sigiriya", usage, near=None, session_token=session, language="en"
        )
        first = found.suggestions[0].google_place_id
        place = await places.details(first, usage, session_token=session, language="en")
    await redis.close()
    print(f"Routes: {[(route.label.value, route.distance_m) for route in routes.routes]}")
    print(f"Place: {place.name}")


if __name__ == "__main__":
    server_key = os.environ.get("GOOGLE_MAPS_SERVER_KEY")
    if not server_key:
        sys.exit("Skipped: set GOOGLE_MAPS_SERVER_KEY in this shell to send real, billed requests.")
    asyncio.run(main(server_key))
