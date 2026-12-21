"""
Module: geoapify_routes.py

Description:
    Geoapify Routing API adapter: request mapping, credit costs and response parsing.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.core.errors import ProviderError
from app.schemas.routes import Step, TravelMode
from app.services.geoapify import GeoapifyClient, GeoapifyRejectedError, parse
from app.services.routing.base import ProviderLeg, ProviderRoute, RouteQuery
from app.services.usage import UsageRecorder

_MODES = {
    TravelMode.DRIVE: "drive",
    TravelMode.TWO_WHEELER: "motorcycle",
    TravelMode.BICYCLE: "bicycle",
    TravelMode.WALK: "walk",
}
# Geoapify ignores tolls and highways for motorcycles, but would still charge for them.
_AVOIDABLE = {
    TravelMode.DRIVE: ("tolls", "highways", "ferries"),
    TravelMode.TWO_WHEELER: ("ferries",),
}
_MATRIX_SIDE_LIMIT = 10


def _whole(value: object) -> object:
    """Round metres and seconds, which can have decimals."""
    return round(value) if isinstance(value, float) else value


Whole = Annotated[int, BeforeValidator(_whole)]


class _Instruction(BaseModel):
    text: str = ""


class _Step(BaseModel):
    distance: Whole = 0
    time: Whole = 0
    instruction: _Instruction = Field(default_factory=_Instruction)


class _Leg(BaseModel):
    distance: Whole
    time: Whole
    steps: list[_Step] = Field(default_factory=list)


class _Waypoint(BaseModel):
    original_index: int


class _Route(BaseModel):
    distance: Whole
    time: Whole
    polyline5: str
    legs: list[_Leg]


class _OptimizedRoute(_Route):
    waypoints: list[_Waypoint]


class _Response[R: _Route](BaseModel):
    results: list[R]


class GeoapifyRoutesProvider:
    """Implements ``RoutingProvider`` with the Geoapify Routing API."""

    name: Literal["geoapify"] = "geoapify"

    def __init__(self, client: GeoapifyClient) -> None:
        """Use a configured Geoapify client."""
        self._client = client

    async def compute_route(self, query: RouteQuery, usage: UsageRecorder) -> ProviderRoute | None:
        """Call the routing endpoint. See ``RoutingProvider``."""
        points = [query.origin, *query.stops, query.destination]
        avoid = [
            name for name in _AVOIDABLE.get(query.travel_mode, ()) if getattr(query.avoid, name)
        ]
        params = {
            "waypoints": "|".join(f"{point.lat},{point.lng}" for point in points),
            "mode": _MODES[query.travel_mode],
            # Typical speeds. Geoapify has no live traffic.
            "traffic": "approximated",
            "details": "polyline5",
            "units": "metric",
            "format": "json",
        }
        if avoid:
            params["avoid"] = "|".join(avoid)
        if query.optimize_order:
            params["optimize_stops"] = "true"
        cost = _credits(len(points), len(avoid), optimize=query.optimize_order)
        try:
            payload = await self._client.get("routing", "/v1/routing", params, usage, cost=cost)
        except GeoapifyRejectedError as error:
            # All values were validated here, so a 400 means that no road is near a point.
            if error.http_status == 400:
                return None
            raise
        stops = len(query.stops)
        if query.optimize_order:
            optimized = parse("routing", payload, _Response[_OptimizedRoute]).results
            if not optimized:
                return None
            indexes = [waypoint.original_index for waypoint in optimized[0].waypoints]
            return _to_route(optimized[0], _stop_order(indexes, stops))
        routes = parse("routing", payload, _Response[_Route]).results
        return _to_route(routes[0], list(range(stops))) if routes else None


def _credits(points: int, avoided: int, *, optimize: bool) -> int:
    """Return what Geoapify charges for a route.

    One credit per leg and per avoided feature. The best order needs a matrix of all stops in
    between. The extra credit per full 500 km is unknown before the call; the reserve in
    ``geoapify_credits_per_day`` covers it.
    """
    between = points - 2
    matrix = between * min(between, _MATRIX_SIDE_LIMIT) if optimize else 0
    return points - 1 + avoided + matrix


def _stop_order(indexes: Sequence[int], stops: int) -> list[int]:
    """Translate the waypoints in travel order to indexes into the request's stops.

    Geoapify counts the origin as 0, so the first stop in between is its waypoint 1.

    Raises:
        ProviderError: If origin or destination moved, or a stop is missing or repeated.
    """
    if sorted(indexes) != list(range(stops + 2)) or (indexes[0], indexes[-1]) != (0, stops + 1):
        raise ProviderError("The map provider sent an unexpected answer.")
    return [index - 1 for index in indexes[1:-1]]


def _to_route(route: _Route, stop_order: list[int]) -> ProviderRoute:
    if len(route.legs) != len(stop_order) + 1:
        raise ProviderError("The map provider sent an unexpected answer.")
    return ProviderRoute(
        distance_m=route.distance,
        duration_s=route.time,
        polyline=route.polyline5,
        legs=[_to_leg(leg) for leg in route.legs],
        stop_order=stop_order,
    )


def _to_leg(leg: _Leg) -> ProviderLeg:
    return ProviderLeg(
        distance_m=leg.distance,
        duration_s=leg.time,
        steps=[
            Step(instruction=step.instruction.text, distance_m=step.distance, duration_s=step.time)
            for step in leg.steps
            if step.instruction.text
        ],
    )
