"""
Module: trips.py

Description:
    Saved trips. Every endpoint works only for the owner of the trip.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.api.deps import UsageDep
from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.core.security import CurrentUser
from app.schemas.common import Language
from app.schemas.routes import ComputeRoutesResponse
from app.schemas.trips import StopsReplace, Trip, TripCreate, TripPage, TripUpdate
from app.services.trip_routes import compute_trip_route

router = APIRouter(prefix="/trips", tags=["trips"], responses=problems(401, 422, 429, 503))

_READ = [Depends(rate_limit(Group.DEFAULT))]
_WRITE = [Depends(rate_limit(Group.WRITES))]

IdempotencyKey = Annotated[
    str | None,
    Header(
        pattern=r"^[\x21-\x7e]{8,128}$",
        description="A new UUID per trip. Retries with the same key and body return the trip "
        "that the first request created.",
    ),
]


@router.get("", summary="List my trips", dependencies=_READ, responses=problems(400))
async def list_trips(
    resources: ResourcesDep,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> TripPage:
    """Return the caller's trips, the most recently changed first."""
    return await resources.trips.page(user, limit=limit, cursor=cursor)


@router.post(
    "",
    summary="Create a trip",
    status_code=status.HTTP_201_CREATED,
    dependencies=_WRITE,
    responses=problems(409),
)
async def create_trip(
    trip: TripCreate,
    resources: ResourcesDep,
    user: CurrentUser,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> Trip:
    """Store a trip with its stops in one step."""
    created, replayed = await resources.trips.create(user, trip, idempotency_key)
    response.headers["Location"] = f"/v1/trips/{created.id}"
    if replayed:
        response.headers["Idempotency-Replayed"] = "true"
    return created


@router.get("/{trip_id}", summary="Read a trip", dependencies=_READ, responses=problems(403, 404))
async def read_trip(trip_id: uuid.UUID, resources: ResourcesDep, user: CurrentUser) -> Trip:
    """Return a trip with its stops and last route."""
    return await resources.trips.get(trip_id, user)


@router.patch(
    "/{trip_id}", summary="Change a trip", dependencies=_WRITE, responses=problems(403, 404)
)
async def update_trip(
    trip_id: uuid.UUID, changes: TripUpdate, resources: ResourcesDep, user: CurrentUser
) -> Trip:
    """Change the given fields. A new mode, departure or option removes the saved route."""
    return await resources.trips.update(trip_id, user, changes)


@router.delete(
    "/{trip_id}",
    summary="Delete a trip",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_WRITE,
    responses=problems(403, 404),
)
async def delete_trip(trip_id: uuid.UUID, resources: ResourcesDep, user: CurrentUser) -> None:
    """Delete a trip with its stops and route. This cannot be undone."""
    await resources.trips.delete(trip_id, user)


@router.put(
    "/{trip_id}/stops",
    summary="Replace the stops",
    dependencies=_WRITE,
    responses=problems(403, 404),
)
async def replace_stops(
    trip_id: uuid.UUID, body: StopsReplace, resources: ResourcesDep, user: CurrentUser
) -> Trip:
    """Store a new ordered list of stops and remove the saved route."""
    return await resources.trips.replace_stops(trip_id, user, body.stops)


@router.post(
    "/{trip_id}/route",
    summary="Compute and save the route",
    dependencies=[Depends(rate_limit(Group.ROUTES))],
    responses=problems(403, 404, 409, 502),
)
async def compute_route(
    trip_id: uuid.UUID,
    resources: ResourcesDep,
    user: CurrentUser,
    usage: UsageDep,
    language: Language = "en",
) -> ComputeRoutesResponse:
    """Route through the stops in their saved order, and store the result with the trip."""
    return await compute_trip_route(
        resources.db, resources.routing, trip_id, user, usage, language=language
    )
