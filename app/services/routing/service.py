"""
Module: service.py

Description:
    Route computation: resolves the request, reuses a cached route if there is one, and
    otherwise asks the provider.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from app.core.cache import Cache, cache_key, round_coordinate
from app.core.config import Settings
from app.core.errors import NotFoundError, UnprocessableError
from app.schemas.common import Coordinate
from app.schemas.routes import ComputeRoutesRequest, ComputeRoutesResponse
from app.services.routing.base import ProviderRoute, RouteQuery, RoutingProvider
from app.services.routing.schedule import schedule
from app.services.usage import UsageRecorder

# A client clock may run slightly behind; older departures are refused.
_PAST_TOLERANCE = timedelta(minutes=5)


def utc_now() -> datetime:
    """Return the current time. Tests replace this function."""
    return datetime.now(UTC)


class _CachedRoute(BaseModel):
    """A route without arrival times, which are added for each request."""

    route: ProviderRoute
    computed_at: datetime


class RoutingService:
    """Computes routes through a provider."""

    def __init__(self, provider: RoutingProvider, cache: Cache, settings: Settings) -> None:
        """Use a routing provider and the shared cache."""
        self._provider = provider
        self._cache = cache
        self._ttl_s = settings.cache_ttl_routes_s

    async def compute(
        self, request: ComputeRoutesRequest, usage: UsageRecorder
    ) -> ComputeRoutesResponse:
        """Return the route with arrival times.

        Raises:
            UnprocessableError: If the departure is in the past.
            NotFoundError: If no route exists.
            RateLimitedError: If the user's credits of the day are used up.
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        now = utc_now()
        departure = _resolve_departure(request.departure_time, now)
        query = _to_query(request)
        key = cache_key("route", provider=self._provider.name, **query.model_dump(mode="json"))
        cached = await self._cache.get(key, _CachedRoute)
        found = cached or await self._fetch(key, query, now, usage)
        dwell_minutes = [stop.dwell_minutes for stop in request.stops]
        route = schedule(found.route, departure, dwell_minutes, with_steps=request.include_steps)
        return ComputeRoutesResponse(
            routes=[route],
            provider=self._provider.name,
            departure_time=departure,
            cached=cached is not None,
            computed_at=found.computed_at,
        )

    async def _fetch(
        self, key: str, query: RouteQuery, now: datetime, usage: UsageRecorder
    ) -> _CachedRoute:
        route = await self._provider.compute_route(query, usage)
        if route is None:
            raise NotFoundError("No route connects these points.", code="route_not_found")
        entry = _CachedRoute(route=route, computed_at=now)
        await self._cache.set(key, entry, self._ttl_s)
        return entry


def _to_query(request: ComputeRoutesRequest) -> RouteQuery:
    """Keep what changes the route. Positions within about 11 m share a cached one."""

    def rounded(point: Coordinate) -> Coordinate:
        return Coordinate(lat=round_coordinate(point.lat), lng=round_coordinate(point.lng))

    return RouteQuery(
        origin=rounded(request.origin),
        destination=rounded(request.destination),
        stops=tuple(rounded(stop) for stop in request.stops),
        travel_mode=request.travel_mode,
        # One stop has only one order, and asking for the best one costs more.
        optimize_order=request.optimize_order and len(request.stops) >= 2,
        avoid=request.avoid,
    )


def _resolve_departure(value: Literal["now"] | datetime, now: datetime) -> datetime:
    """Return the departure, or the current time if it is immediate or just passed."""
    if value == "now":
        return now
    if value < now - _PAST_TOLERANCE:
        raise UnprocessableError("departure_time is in the past.", code="departure_in_past")
    return max(value, now)
