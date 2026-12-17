"""
Module: google_routes.py

Description:
    Google Routes API adapter: request mapping, strict field masks, billing tiers
    and response parsing.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from datetime import UTC
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, ValidationError
from pydantic.alias_generators import to_camel

from app.core.errors import ProviderError
from app.core.logging import get_logger
from app.schemas.common import Coordinate
from app.schemas.routes import MatrixElement, Step, TrafficSegment, TravelMode
from app.services.google import GoogleClient
from app.services.routing.base import (
    MatrixQuery,
    ProviderLeg,
    ProviderRoute,
    RouteQuery,
    TrafficLevel,
)
from app.services.usage import UsageRecorder

logger = get_logger(__name__)

_ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
_MATRIX_URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
_MOTORISED = frozenset({TravelMode.DRIVE, TravelMode.TWO_WHEELER})
_PREFERENCE = {
    TrafficLevel.NONE: "TRAFFIC_UNAWARE",
    TrafficLevel.AWARE: "TRAFFIC_AWARE",
    TrafficLevel.OPTIMAL: "TRAFFIC_AWARE_OPTIMAL",
}

_BASE_FIELDS = (
    "routes.distanceMeters",
    "routes.duration",
    "routes.staticDuration",
    "routes.polyline.encodedPolyline",
    "routes.legs.distanceMeters",
    "routes.legs.duration",
    "routes.legs.staticDuration",
)
_TRAFFIC_FIELDS = ("routes.travelAdvisory.speedReadingIntervals",)
_ORDER_FIELDS = ("routes.optimizedIntermediateWaypointIndex",)
_STEP_FIELDS = (
    "routes.legs.steps.distanceMeters",
    "routes.legs.steps.staticDuration",
    "routes.legs.steps.navigationInstruction",
)
# Without "status", failed pairs would look like successful ones.
_MATRIX_FIELDS = (
    "originIndex,destinationIndex,status,condition,distanceMeters,duration,staticDuration"
)


def _parse_duration(value: object) -> object:
    """Convert Google's "123.4s" to whole seconds."""
    if isinstance(value, str) and value.endswith("s"):
        return round(float(value[:-1]))
    return value


Seconds = Annotated[int, BeforeValidator(_parse_duration)]


class _GoogleModel(BaseModel):
    """Google omits fields that hold a zero or empty value, hence the defaults below."""

    model_config = ConfigDict(alias_generator=to_camel)


class _Instruction(_GoogleModel):
    maneuver: str | None = None
    instructions: str = ""


class _Step(_GoogleModel):
    distance_meters: int = 0
    static_duration: Seconds = 0
    navigation_instruction: _Instruction | None = None


class _Leg(_GoogleModel):
    distance_meters: int = 0
    duration: Seconds = 0
    static_duration: Seconds = 0
    steps: list[_Step] = Field(default_factory=list)


class _Interval(_GoogleModel):
    start_polyline_point_index: int = 0
    end_polyline_point_index: int = 0
    speed: str = "SPEED_UNSPECIFIED"


class _Advisory(_GoogleModel):
    speed_reading_intervals: list[_Interval] = Field(default_factory=list)


class _Polyline(_GoogleModel):
    encoded_polyline: str


class _Route(_GoogleModel):
    distance_meters: int = 0
    duration: Seconds
    static_duration: Seconds
    polyline: _Polyline
    legs: list[_Leg]
    travel_advisory: _Advisory = Field(default_factory=_Advisory)
    optimized_intermediate_waypoint_index: list[int] = Field(default_factory=list)


class _RoutesResponse(_GoogleModel):
    routes: list[_Route] = Field(default_factory=list)


class _Status(_GoogleModel):
    code: int = 0


class _MatrixItem(_GoogleModel):
    origin_index: int = 0
    destination_index: int = 0
    status: _Status = Field(default_factory=_Status)
    condition: str = ""
    distance_meters: int = 0
    duration: Seconds = 0
    static_duration: Seconds = 0


_MATRIX_ADAPTER = TypeAdapter(list[_MatrixItem])


class GoogleRoutesProvider:
    """Implements ``RoutingProvider`` with the Google Routes API v2."""

    name: Literal["google"] = "google"

    def __init__(self, client: GoogleClient) -> None:
        """Use a configured Google client."""
        self._client = client

    async def compute_routes(self, query: RouteQuery, usage: UsageRecorder) -> list[ProviderRoute]:
        """Call computeRoutes. See ``RoutingProvider``."""
        payload = await self._client.request(
            "compute_routes",
            "POST",
            _ROUTES_URL,
            field_mask=_route_fields(query),
            json=_route_body(query),
        )
        usage.record(f"routes.compute_routes.{_tier(query)}")
        try:
            response = _RoutesResponse.model_validate(payload)
        except ValidationError as error:
            raise _unexpected("compute_routes", error) from error
        return [_to_route(route, query) for route in response.routes]

    async def compute_matrix(self, query: MatrixQuery, usage: UsageRecorder) -> list[MatrixElement]:
        """Call computeRouteMatrix. See ``RoutingProvider``."""
        body: dict[str, Any] = {
            "origins": [{"waypoint": _waypoint(point)} for point in query.origins],
            "destinations": [{"waypoint": _waypoint(point)} for point in query.destinations],
            "travelMode": query.travel_mode,
            **_traffic_options(query),
        }
        payload = await self._client.request(
            "compute_route_matrix", "POST", _MATRIX_URL, field_mask=_MATRIX_FIELDS, json=body
        )
        usage.record(
            f"routes.compute_route_matrix.{_tier(query)}",
            len(query.origins) * len(query.destinations),
        )
        try:
            items = _MATRIX_ADAPTER.validate_python(payload)
        except ValidationError as error:
            raise _unexpected("compute_route_matrix", error) from error
        return [_to_element(item) for item in items]


def _unexpected(operation: str, error: ValidationError) -> ProviderError:
    """Log which fields were wrong, without their values."""
    fields = [".".join(map(str, item["loc"])) for item in error.errors()[:5]]
    logger.error("provider.unexpected_response", operation=operation, fields=fields)
    return ProviderError("The map provider sent an unexpected answer.")


def _tier(query: RouteQuery | MatrixQuery) -> str:
    """Return the billing tier that Google applies to a request."""
    if query.travel_mode is TravelMode.TWO_WHEELER:
        return "enterprise"
    if query.traffic is not TrafficLevel.NONE:
        return "pro"
    if isinstance(query, RouteQuery) and query.optimize_order:
        return "pro"
    return "essentials"


def _waypoint(point: Coordinate) -> dict[str, Any]:
    return {"location": {"latLng": {"latitude": point.lat, "longitude": point.lng}}}


def _traffic_options(query: RouteQuery | MatrixQuery) -> dict[str, Any]:
    """Return traffic preference and departure. Both are only valid for motorised modes."""
    if query.travel_mode not in _MOTORISED:
        return {}
    options: dict[str, Any] = {"routingPreference": _PREFERENCE[query.traffic]}
    if query.traffic is not TrafficLevel.NONE and query.departure is not None:
        departure = query.departure.astimezone(UTC)
        options["departureTime"] = departure.strftime("%Y-%m-%dT%H:%M:%SZ")
    return options


def _route_body(query: RouteQuery) -> dict[str, Any]:
    body: dict[str, Any] = {
        "origin": _waypoint(query.origin),
        "destination": _waypoint(query.destination),
        "travelMode": query.travel_mode,
        "languageCode": query.language,
        "regionCode": "lk",
        "units": "METRIC",
        **_traffic_options(query),
    }
    if query.stops:
        body["intermediates"] = [_waypoint(stop) for stop in query.stops]
    if query.alternatives:
        body["computeAlternativeRoutes"] = True
    if query.optimize_order:
        body["optimizeWaypointOrder"] = True
    if query.traffic is not TrafficLevel.NONE:
        body["extraComputations"] = ["TRAFFIC_ON_POLYLINE"]
    if query.travel_mode in _MOTORISED:
        body["routeModifiers"] = {
            "avoidTolls": query.avoid.tolls,
            "avoidHighways": query.avoid.highways,
            "avoidFerries": query.avoid.ferries,
        }
    return body


def _route_fields(query: RouteQuery) -> str:
    fields = list(_BASE_FIELDS)
    if query.traffic is not TrafficLevel.NONE:
        fields += _TRAFFIC_FIELDS
    if query.optimize_order:
        fields += _ORDER_FIELDS
    if query.include_steps:
        fields += _STEP_FIELDS
    return ",".join(fields)


def _to_route(route: _Route, query: RouteQuery) -> ProviderRoute:
    return ProviderRoute(
        distance_m=route.distance_meters,
        duration_s=route.duration,
        static_duration_s=route.static_duration,
        polyline=route.polyline.encoded_polyline,
        traffic_segments=[
            TrafficSegment(
                start=item.start_polyline_point_index,
                end=item.end_polyline_point_index,
                speed=item.speed,
            )
            for item in route.travel_advisory.speed_reading_intervals
            if item.speed in ("NORMAL", "SLOW", "TRAFFIC_JAM")
        ],
        legs=[_to_leg(leg, with_steps=query.include_steps) for leg in route.legs],
        stop_order=route.optimized_intermediate_waypoint_index or list(range(len(query.stops))),
    )


def _to_leg(leg: _Leg, *, with_steps: bool) -> ProviderLeg:
    steps = [
        Step(
            instruction=step.navigation_instruction.instructions,
            maneuver=step.navigation_instruction.maneuver,
            distance_m=step.distance_meters,
            duration_s=step.static_duration,
        )
        for step in leg.steps
        if step.navigation_instruction
    ]
    return ProviderLeg(
        distance_m=leg.distance_meters,
        duration_s=leg.duration,
        static_duration_s=leg.static_duration,
        steps=steps if with_steps else None,
    )


def _to_element(item: _MatrixItem) -> MatrixElement:
    if item.status.code != 0 or item.condition != "ROUTE_EXISTS":
        return MatrixElement(
            origin_index=item.origin_index,
            destination_index=item.destination_index,
            reachable=False,
        )
    return MatrixElement(
        origin_index=item.origin_index,
        destination_index=item.destination_index,
        reachable=True,
        distance_m=item.distance_meters,
        duration_s=item.duration,
        static_duration_s=item.static_duration,
    )
