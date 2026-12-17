"""
Module: trip_routes.py

Description:
    Computes the route of a saved trip and stores it.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from typing import Literal

from pydantic import AwareDatetime, TypeAdapter, ValidationError

from app.core.errors import ConflictError, NotFoundError
from app.core.security import User
from app.db.pool import Database
from app.db.queries import trips as queries
from app.schemas.common import Language
from app.schemas.routes import ComputeRoutesRequest, ComputeRoutesResponse, Leg
from app.schemas.trips import TripOptions
from app.services.routing.service import RoutingService, utc_now
from app.services.trips import ensure_trip_owner
from app.services.usage import UsageRecorder

_LEGS = TypeAdapter(list[Leg])


async def compute_trip_route(
    db: Database,
    routing: RoutingService,
    trip_id: uuid.UUID,
    user: User,
    usage: UsageRecorder,
    *,
    language: Language,
) -> ComputeRoutesResponse:
    """Compute a trip's route in the order of its stops and save it.

    No database connection is held while the provider works, because the pool is small.

    Raises:
        NotFoundError: If the trip or a route does not exist.
        ForbiddenError: If the trip belongs to someone else.
        ConflictError: If the trip cannot be routed, or changed in the meantime.
        ProviderError: If the provider fails. The earlier route is kept.
    """
    async with db.transaction(readonly=True) as connection:
        await ensure_trip_owner(connection, trip_id, user)
        inputs = await queries.fetch_route_inputs(connection, trip_id)
    if inputs is None:
        raise NotFoundError("This trip does not exist.")

    response = await routing.compute(_to_request(inputs, language), usage)
    route = response.routes[0]

    async with db.transaction() as connection:
        await ensure_trip_owner(connection, trip_id, user, lock=True)
        # Saving a route for stops that are no longer there would mislead the user.
        if await queries.fetch_route_inputs(connection, trip_id) != inputs:
            raise ConflictError("The trip changed while its route was computed. Try again.")
        await queries.upsert_route(
            connection,
            trip_id,
            provider=response.provider,
            polyline=route.polyline,
            distance_m=route.distance_m,
            duration_s=route.duration_s,
            static_duration_s=route.static_duration_s,
            legs_json=_LEGS.dump_json(route.legs).decode(),
        )
    return response


def _to_request(inputs: queries.RouteInputs, language: Language) -> ComputeRoutesRequest:
    """Translate the stored trip: the first stop is the origin, the last the destination."""
    trip, stops = inputs.trip, inputs.stops
    if len(stops) < 2:
        raise ConflictError("A route needs at least two stops.", code="trip_not_routable")
    depart_at: AwareDatetime | None = trip["depart_at"]
    # An old trip is planned again from now, not refused.
    departure: Literal["now"] | AwareDatetime = (
        depart_at if depart_at is not None and depart_at > utc_now() else "now"
    )
    origin, *between, destination = stops
    try:
        return ComputeRoutesRequest.model_validate(
            {
                "origin": {"lat": origin["lat"], "lng": origin["lng"]},
                "destination": {"lat": destination["lat"], "lng": destination["lng"]},
                "stops": [
                    {"lat": stop["lat"], "lng": stop["lng"], "dwell_minutes": stop["dwell_minutes"]}
                    for stop in between
                ],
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
