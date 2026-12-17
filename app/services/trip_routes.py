"""
Module: trip_routes.py

Description:
    Computes the route of a saved trip. The route itself is never stored.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import uuid
from collections.abc import Mapping
from typing import Literal

from pydantic import AwareDatetime, ValidationError

from app.core.errors import ConflictError, NotFoundError
from app.core.security import User
from app.db.pool import Database
from app.db.queries import trips as queries
from app.schemas.common import Language
from app.schemas.routes import ComputeRoutesRequest, ComputeRoutesResponse
from app.schemas.trips import TripOptions
from app.services.places import PlacesService
from app.services.routing.service import RoutingService, utc_now
from app.services.trips import ensure_trip_owner
from app.services.usage import UsageRecorder

Positions = Mapping[str, tuple[float, float]]


async def compute_trip_route(
    db: Database,
    routing: RoutingService,
    places: PlacesService,
    trip_id: uuid.UUID,
    user: User,
    usage: UsageRecorder,
    *,
    language: Language,
) -> ComputeRoutesResponse:
    """Compute a trip's route in the order of its stops.

    No database connection is held while the provider works, because the pool is small.

    Raises:
        NotFoundError: If the trip or a route does not exist.
        ForbiddenError: If the trip belongs to someone else.
        ConflictError: If the trip cannot be routed.
        ProviderError: If the provider fails.
    """
    async with db.transaction(readonly=True) as connection:
        await ensure_trip_owner(connection, trip_id, user)
        inputs = await queries.fetch_route_inputs(connection, trip_id)
    if inputs is None:
        raise NotFoundError("This trip does not exist.")

    if len(inputs.stops) < 2:
        raise ConflictError("A route needs at least two stops.", code="trip_not_routable")
    positions = await _look_up_cleared(inputs, places, usage)
    if positions:
        async with db.transaction() as connection:
            await queries.restore_google_positions(connection, trip_id, positions)
    return await routing.compute(_to_request(inputs, positions, language), usage)


async def _look_up_cleared(
    inputs: queries.RouteInputs, places: PlacesService, usage: UsageRecorder
) -> Positions:
    """Ask Google again for positions that were cleared before their 30 days ended."""
    ids = list({stop["google_place_id"] for stop in inputs.stops if stop["lat"] is None})
    # Waiting for all of them keeps every billed call in the usage record, even if one fails.
    found = await asyncio.gather(
        *(places.position(place_id, usage) for place_id in ids), return_exceptions=True
    )
    positions: dict[str, tuple[float, float]] = {}
    for place_id, result in zip(ids, found, strict=True):
        if isinstance(result, NotFoundError):
            raise ConflictError(
                "A stop's place no longer exists on Google Maps. Choose it again.",
                code="trip_not_routable",
            ) from result
        if isinstance(result, BaseException):
            raise result
        positions[place_id] = result
    return positions


def _to_request(
    inputs: queries.RouteInputs, positions: Positions, language: Language
) -> ComputeRoutesRequest:
    """Translate the stored trip: the first stop is the origin, the last the destination."""
    trip = inputs.trip
    depart_at: AwareDatetime | None = trip["depart_at"]
    # An old trip is planned again from now, not refused.
    departure: Literal["now"] | AwareDatetime = (
        depart_at if depart_at is not None and depart_at > utc_now() else "now"
    )
    points = []
    for stop in inputs.stops:
        lat, lng = stop["lat"], stop["lng"]
        if lat is None:
            lat, lng = positions[stop["google_place_id"]]
        points.append({"lat": lat, "lng": lng, "dwell_minutes": stop["dwell_minutes"]})
    origin, *between, destination = points
    try:
        return ComputeRoutesRequest.model_validate(
            {
                "origin": {"lat": origin["lat"], "lng": origin["lng"]},
                "destination": {"lat": destination["lat"], "lng": destination["lng"]},
                "stops": between,
                "travel_mode": trip["travel_mode"],
                "departure_time": departure,
                "alternatives": False,
                "avoid": TripOptions.model_validate_json(trip["options"]).avoid,
                "include_steps": True,
                "language": language,
            }
        )
    except ValidationError as error:
        # Clients can also write trips through Supabase, which checks less than this API.
        raise ConflictError(
            "The saved trip has stops outside Sri Lanka or unknown options.",
            code="trip_not_routable",
        ) from error
