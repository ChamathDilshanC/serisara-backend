"""
Module: service.py

Description:
    Route computation: decides how much traffic data to pay for, uses the cache,
    calls the provider and ranks the result.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import math
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any, Literal

from pydantic import BaseModel

from app.core.cache import Cache, cache_key, round_coordinate
from app.core.config import Settings
from app.core.errors import NotFoundError, ProviderError, UnprocessableError
from app.schemas.common import Coordinate
from app.schemas.routes import (
    ComputeRoutesRequest,
    ComputeRoutesResponse,
    MatrixElement,
    MatrixRequest,
    MatrixResponse,
    TravelMode,
)
from app.services.routing.base import (
    MatrixQuery,
    ProviderRoute,
    RouteQuery,
    RoutingProvider,
    TrafficLevel,
)
from app.services.routing.ranking import rank_routes
from app.services.usage import UsageRecorder

_TRAFFIC_MODES = frozenset({TravelMode.DRIVE, TravelMode.TWO_WHEELER})
_TRAFFIC_BUCKET_S = 300
# A client clock may run slightly behind; older departures are refused.
_PAST_TOLERANCE = timedelta(minutes=5)
_EARTH_RADIUS_KM = 6371.0


class CachedRoutes(BaseModel):
    """What is stored for a route request."""

    routes: list[ProviderRoute]
    computed_at: datetime


class CachedMatrix(BaseModel):
    """What is stored for a matrix request."""

    elements: list[MatrixElement]
    computed_at: datetime


def utc_now() -> datetime:
    """Return the current time. Tests replace this function."""
    return datetime.now(UTC)


class RoutingService:
    """Computes routes and matrices through a provider."""

    def __init__(self, provider: RoutingProvider, cache: Cache, settings: Settings) -> None:
        """Combine a provider with the shared cache."""
        self._provider = provider
        self._cache = cache
        self._settings = settings

    async def compute(
        self, request: ComputeRoutesRequest, usage: UsageRecorder
    ) -> ComputeRoutesResponse:
        """Return ranked routes, from the cache if an equal request was made recently.

        Raises:
            UnprocessableError: If the departure is in the past.
            NotFoundError: If no route exists.
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        now = utc_now()
        departure = _resolve_departure(request.departure_time, now)
        query = self._route_query(request, departure, now)
        key = self._route_key(query, departure or now)

        stored = await self._cache.get(key, CachedRoutes)
        cached = stored is not None
        if stored is None:
            routes = await self._provider.compute_routes(query, usage)
            _check_shape(routes, query)
            stored = CachedRoutes(routes=routes, computed_at=now)
            # "No route" is stored too: asking again would cost money and change nothing.
            await self._cache.set(key, stored, self._ttl(query.traffic))
        if not stored.routes:
            raise NotFoundError("No route connects these points.", code="route_not_found")

        start = departure or now
        return ComputeRoutesResponse(
            routes=rank_routes(stored.routes, start, [s.dwell_minutes for s in request.stops]),
            provider=self._provider.name,
            traffic_included=query.traffic is not TrafficLevel.NONE,
            departure_time=start,
            cached=cached,
            computed_at=stored.computed_at,
        )

    async def matrix(self, request: MatrixRequest, usage: UsageRecorder) -> MatrixResponse:
        """Return travel times for every origin and destination.

        Raises:
            UnprocessableError: If the matrix is too large or the departure is in the past.
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        size = len(request.origins) * len(request.destinations)
        limit = self._settings.matrix_max_elements
        if size > limit:
            raise UnprocessableError(
                f"Origins times destinations may be at most {limit}, but this is {size}.",
                code="matrix_too_large",
            )
        now = utc_now()
        departure = _resolve_departure(request.departure_time, now)
        query = MatrixQuery(
            origins=tuple(request.origins),
            destinations=tuple(request.destinations),
            travel_mode=request.travel_mode,
            traffic=self._traffic_level(request.traffic, request.travel_mode, departure, now),
            departure=departure,
        )
        key = cache_key(
            "matrix",
            provider=self._provider.name,
            origins=_rounded(query.origins),
            destinations=_rounded(query.destinations),
            mode=query.travel_mode,
            traffic=query.traffic,
            bucket=_bucket(query.traffic, departure or now),
        )
        stored = await self._cache.get(key, CachedMatrix)
        cached = stored is not None
        if stored is None:
            elements = await self._provider.compute_matrix(query, usage)
            elements.sort(key=lambda item: (item.origin_index, item.destination_index))
            stored = CachedMatrix(elements=elements, computed_at=now)
            await self._cache.set(key, stored, self._ttl(query.traffic))
        return MatrixResponse(
            elements=stored.elements,
            provider=self._provider.name,
            traffic_included=query.traffic is not TrafficLevel.NONE,
            cached=cached,
            computed_at=stored.computed_at,
        )

    def _route_query(
        self, request: ComputeRoutesRequest, departure: datetime | None, now: datetime
    ) -> RouteQuery:
        """Drop options that have no effect, so that equal requests share a cache entry."""
        optimize = request.optimize_order and len(request.stops) >= 2
        traffic = self._traffic_level(request.traffic, request.travel_mode, departure, now)
        points = [request.origin, *request.stops, request.destination]
        # Google rejects TRAFFIC_AWARE_OPTIMAL combined with order optimisation.
        is_long = _length_km(points) >= self._settings.traffic_optimal_min_km
        if traffic is TrafficLevel.AWARE and is_long and not optimize:
            traffic = TrafficLevel.OPTIMAL
        return RouteQuery(
            origin=request.origin,
            destination=request.destination,
            stops=tuple(request.stops),
            travel_mode=request.travel_mode,
            traffic=traffic,
            departure=departure,
            # Google never returns alternatives for a route with stops.
            alternatives=request.alternatives and not request.stops,
            optimize_order=optimize,
            avoid=request.avoid,
            include_steps=request.include_steps,
            language=request.language if request.include_steps else "en",
        )

    def _traffic_level(
        self, wanted: bool, mode: TravelMode, departure: datetime | None, now: datetime
    ) -> TrafficLevel:
        """Pay for live traffic only when it says something about the departure time."""
        window = timedelta(hours=self._settings.traffic_window_hours)
        is_near = departure is None or departure - now <= window
        if wanted and mode in _TRAFFIC_MODES and is_near:
            return TrafficLevel.AWARE
        return TrafficLevel.NONE

    def _ttl(self, traffic: TrafficLevel) -> int:
        if traffic is TrafficLevel.NONE:
            return self._settings.cache_ttl_routes_static_s
        return self._settings.cache_ttl_routes_traffic_s

    def _route_key(self, query: RouteQuery, start: datetime) -> str:
        return cache_key(
            "routes",
            provider=self._provider.name,
            points=_rounded([query.origin, *query.stops, query.destination]),
            mode=query.travel_mode,
            traffic=query.traffic,
            bucket=_bucket(query.traffic, start),
            alternatives=query.alternatives,
            optimize=query.optimize_order,
            avoid=query.avoid.model_dump(),
            steps=query.include_steps,
            language=query.language,
        )


def _resolve_departure(value: Literal["now"] | datetime, now: datetime) -> datetime | None:
    """Return the future departure, or None for an immediate start."""
    if value == "now":
        return None
    if value < now - _PAST_TOLERANCE:
        raise UnprocessableError("departure_time is in the past.", code="departure_in_past")
    return value if value > now else None


def _check_shape(routes: Sequence[ProviderRoute], query: RouteQuery) -> None:
    """Refuse an answer that later steps could not interpret."""
    stops = len(query.stops)
    for route in routes:
        if len(route.legs) != stops + 1 or sorted(route.stop_order) != list(range(stops)):
            raise ProviderError("The map provider sent an unexpected answer.")


def _bucket(traffic: TrafficLevel, start: datetime) -> int | None:
    """Return the 5-minute bucket of the departure, or None if time does not matter."""
    if traffic is TrafficLevel.NONE:
        return None
    return int(start.timestamp()) // _TRAFFIC_BUCKET_S


def _rounded(points: Sequence[Coordinate]) -> list[list[Any]]:
    return [[round_coordinate(point.lat), round_coordinate(point.lng)] for point in points]


def _length_km(points: Sequence[Coordinate]) -> float:
    """Return the straight-line length through all points (haversine)."""
    total = 0.0
    for start, end in pairwise(points):
        lat1, lat2 = math.radians(start.lat), math.radians(end.lat)
        half_lat = (lat2 - lat1) / 2
        half_lng = math.radians(end.lng - start.lng) / 2
        chord = math.sin(half_lat) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(half_lng) ** 2
        total += 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(chord))
    return total
