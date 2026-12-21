"""
Module: resources.py

Description:
    Long-lived clients shared by all requests of one process, and the lifespan
    that opens and closes them.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Request
from upstash_redis.asyncio import Redis

from app.core.cache import Cache
from app.core.config import Settings
from app.core.ratelimit import CreditBudget, ProviderPace, RateLimiter
from app.core.redis import RedisGuard, create_redis
from app.db.pool import Database
from app.services.account import AccountService
from app.services.discover import DiscoverService
from app.services.explore import ExploreService
from app.services.geoapify import GeoapifyClient
from app.services.met_norway import MetNorwayClient
from app.services.offline import OfflineService
from app.services.places import PlacesService
from app.services.routing.geoapify_routes import GeoapifyRoutesProvider
from app.services.routing.service import RoutingService
from app.services.storage import StorageService
from app.services.supabase_auth import SupabaseAuth
from app.services.trips import TripService
from app.services.weather import WeatherService


@dataclass(frozen=True, slots=True)
class Resources:
    """Clients created once per warm instance."""

    settings: Settings
    http: httpx.AsyncClient
    redis: Redis
    db: Database
    cache: Cache
    rate_limiter: RateLimiter
    routing: RoutingService
    places: PlacesService
    discover: DiscoverService
    explore: ExploreService
    weather: WeatherService
    trips: TripService
    offline: OfflineService
    account: AccountService


def build_resources(
    settings: Settings, http: httpx.AsyncClient, redis: Redis, db: Database
) -> Resources:
    """Assemble the clients and everything that is built on them."""
    guard = RedisGuard(redis, settings.redis_timeout_s)
    cache = Cache(guard)
    rate_limiter = RateLimiter(guard, settings)
    storage = StorageService(http, settings)
    geoapify = GeoapifyClient(http, settings.geoapify_api_key, CreditBudget(guard, settings))
    discover = DiscoverService(db, cache, settings)
    pace = ProviderPace(guard, "met-norway", settings.met_norway_requests_per_second)
    met_norway = MetNorwayClient(http, pace, cache, settings)
    return Resources(
        settings=settings,
        http=http,
        redis=redis,
        db=db,
        cache=cache,
        rate_limiter=rate_limiter,
        routing=RoutingService(GeoapifyRoutesProvider(geoapify), cache, settings),
        places=PlacesService(geoapify, db, cache, settings),
        discover=discover,
        explore=ExploreService(discover, geoapify, cache, settings),
        weather=WeatherService(met_norway, cache, settings),
        trips=TripService(db, cache),
        offline=OfflineService(db, storage),
        account=AccountService(db, cache, rate_limiter, storage, SupabaseAuth(http, settings)),
    )


def publish_resources(app: FastAPI, resources: Resources) -> None:
    """Make the clients reachable from requests."""
    app.state.resources = resources
    # Read by app.core.ratelimit, which must not depend on this layer.
    app.state.rate_limiter = resources.rate_limiter


@asynccontextmanager
async def open_resources(settings: Settings) -> AsyncIterator[Resources]:
    """Create all clients and close them on exit. Opens no network connection."""
    db = Database(
        settings.database_url.get_secret_value(),
        max_size=settings.db_pool_max_size,
        timeout_s=settings.db_timeout_s,
    )
    await db.open()
    redis = create_redis(settings)
    try:
        async with httpx.AsyncClient(follow_redirects=False) as http:
            yield build_resources(settings, http, redis, db)
    finally:
        await redis.close()
        await db.close()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """FastAPI lifespan that publishes the clients on ``app.state``."""
    async with open_resources(app.state.settings) as resources:
        publish_resources(app, resources)
        yield


def get_resources(request: Request) -> Resources:
    """Return the shared clients of the running application."""
    resources: Resources = request.app.state.resources
    return resources


ResourcesDep = Annotated[Resources, Depends(get_resources)]
