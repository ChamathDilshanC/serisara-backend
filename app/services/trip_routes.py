"""
Module: trip_routes.py

Description:
    Computes the route of a saved trip. The route itself is never stored.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import uuid
from typing import Literal

from pydantic import AwareDatetime, ValidationError

from app.core.errors import ConflictError, NotFoundError
from app.core.security import User
from app.db.pool import Database
from app.db.queries import trips as queries
from app.schemas.routes import ComputeRoutesRequest, ComputeRoutesResponse
from app.schemas.trips import TripOptions
from app.services.routing.service import RoutingService, utc_now
from app.services.trips import ensure_trip_owner
from app.services.usage import UsageRecorder


async def compute_trip_route(
    db: Database,
    routing: RoutingService,
    trip_id: uuid.UUID,
    user: User,
    usage: UsageRecorder,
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
    if any(stop["lat"] is None for stop in inputs.stops):
        # The position came from Google and has expired. Nothing here can look it up again.
        raise ConflictError(
            "A stop has no position any more. Choose its place again.", code="trip_not_routable"
        )
    return await routing.compute(_to_request(inputs), usage)


def _to_request(inputs: queries.RouteInputs) -> ComputeRoutesRequest:
    """Translate the stored trip: the first stop is the origin, the last the destination."""
    trip = inputs.trip
    depart_at: AwareDatetime | None = trip["depart_at"]
    # An old trip is planned again from now, not refused.
    departure: Literal["now"] | AwareDatetime = (
        depart_at if depart_at is not None and depart_at > utc_now() else "now"
    )
    points = [{key: stop[key] for key in ("lat", "lng", "dwell_minutes")} for stop in inputs.stops]
    origin, *between, destination = points
    try:
        return ComputeRoutesRequest.model_validate(
            {
                "origin": {"lat": origin["lat"], "lng": origin["lng"]},
                "destination": {"lat": destination["lat"], "lng": destination["lng"]},
                "stops": between,
                "travel_mode": trip["travel_mode"],
                "departure_time": departure,
                "avoid": TripOptions.model_validate_json(trip["options"]).avoid,
                "include_steps": True,
            }
        )
    except ValidationError as error:
        # Clients can also write trips through Supabase, which checks less than this API.
        raise ConflictError(
            "The saved trip has stops outside Sri Lanka or unknown options.",
            code="trip_not_routable",
        ) from error
