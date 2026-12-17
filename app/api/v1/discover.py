"""
Module: discover.py

Description:
    Discovery of curated places. Works without sign-in, with lower limits.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.schemas.common import Latitude, Longitude
from app.schemas.places import (
    AlongRouteResponse,
    CuratedPlaceDetails,
    NearbyResponse,
    PlaceSort,
)

router = APIRouter(
    prefix="/discover",
    tags=["discover"],
    dependencies=[Depends(rate_limit(Group.DISCOVER))],
    responses=problems(422, 429, 503),
)


@router.get("/nearby", summary="Find places near a point")
async def nearby(
    resources: ResourcesDep,
    lat: Annotated[Latitude, Query()],
    lng: Annotated[Longitude, Query()],
    radius_m: Annotated[int, Query(ge=100, le=50_000)] = 10_000,
    category: Annotated[str | None, Query(pattern=r"^[a-z][a-z0-9-]{0,39}$")] = None,
    sort: PlaceSort = PlaceSort.DISTANCE,
    hidden_gems_only: bool = False,
) -> NearbyResponse:
    """Return published places within a radius. An unknown category matches nothing."""
    return await resources.discover.nearby(
        lat, lng, radius_m, category, sort=sort, hidden_gems_only=hidden_gems_only
    )


@router.get("/places/{place_id}", summary="Read a curated place", responses=problems(404))
async def curated_place(place_id: uuid.UUID, resources: ResourcesDep) -> CuratedPlaceDetails:
    """Return one published place with its photos, tips and average rating."""
    return await resources.discover.place(place_id)


@router.get("/along-route", summary="Find hidden gems along a route")
async def along_route(
    resources: ResourcesDep,
    polyline: Annotated[
        str,
        Query(min_length=4, max_length=8000, description="Encoded polyline, precision 5."),
    ],
    buffer_m: Annotated[int, Query(ge=100, le=20_000)] = 2_000,
) -> AlongRouteResponse:
    """Return published hidden gems within a distance of the route line."""
    return await resources.discover.along_route(polyline, buffer_m)
