"""
Module: trips.py

Description:
    Saved trips. Every endpoint works only for the owner of the trip.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

from fastapi import APIRouter, Depends

from app.api.deps import UsageDep
from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.core.security import CurrentUser
from app.schemas.common import Language
from app.schemas.routes import ComputeRoutesResponse
from app.services.trip_routes import compute_trip_route

router = APIRouter(
    prefix="/trips", tags=["trips"], responses=problems(401, 403, 404, 409, 422, 429, 503)
)


@router.post(
    "/{trip_id}/route",
    summary="Compute and save the route",
    dependencies=[Depends(rate_limit(Group.ROUTES))],
    responses=problems(502),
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
