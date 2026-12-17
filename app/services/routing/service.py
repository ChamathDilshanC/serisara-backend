"""
Module: service.py

Description:
    Route computation: decides how much traffic data to pay for, calls the provider
    and ranks the result. Nothing is stored, because Google's terms forbid it.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import math
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Literal

from app.core.config import Settings
from app.core.errors import NotFoundError, ProviderError, UnprocessableError
from app.schemas.common import Coordinate
from app.schemas.routes import (
    ComputeRoutesRequest,
    ComputeRoutesResponse,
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
# A client clock may run slightly behind; older departures are refused.
_PAST_TOLERANCE = timedelta(minutes=5)
_EARTH_RADIUS_KM = 6371.0


def utc_now() -> datetime:
    """Return the current time. Tests replace this function."""
    return datetime.now(UTC)


class RoutingService:
    """Computes routes and matrices through a provider."""

    def __init__(self, provider: RoutingProvider, settings: Settings) -> None:
        """Use a routing provider."""
        self._provider = provider
        self._settings = settings

    async def compute(
        self, request: ComputeRoutesRequest, usage: UsageRecorder
    ) -> ComputeRoutesResponse:
        """Return freshly computed, ranked routes.

        Raises:
            UnprocessableError: If the departure is in the past.
            NotFoundError: If no route exists.
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        now = utc_now()
        departure = _resolve_departure(request.departure_time, now)
        query = self._route_query(request, departure, now)
        routes = await self._provider.compute_routes(query, usage)
        _check_shape(routes, query)
        if not routes:
            raise NotFoundError("No route connects these points.", code="route_not_found")

        start = departure or now
        return ComputeRoutesResponse(
            routes=rank_routes(routes, start, [s.dwell_minutes for s in request.stops]),
            provider=self._provider.name,
            traffic_included=query.traffic is not TrafficLevel.NONE,
            departure_time=start,
            computed_at=now,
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
        elements = await self._provider.compute_matrix(query, usage)
        elements.sort(key=lambda item: (item.origin_index, item.destination_index))
        return MatrixResponse(
            elements=elements,
            provider=self._provider.name,
            traffic_included=query.traffic is not TrafficLevel.NONE,
            computed_at=now,
        )

    def _route_query(
        self, request: ComputeRoutesRequest, departure: datetime | None, now: datetime
    ) -> RouteQuery:
        """Drop options that have no effect, because some of them raise the price."""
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
