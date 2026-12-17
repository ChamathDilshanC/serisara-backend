"""
Module: places.py

Description:
    Place search, place details and reviews.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from app.api.deps import UsageDep, no_store
from app.api.resources import ResourcesDep
from app.core.errors import UnprocessableError, problems
from app.core.ratelimit import Group, rate_limit
from app.core.security import CurrentUser
from app.schemas.common import Language, Latitude, Longitude, Text
from app.schemas.places import (
    AutocompleteResponse,
    GooglePlaceId,
    PlaceDetails,
    Review,
    ReviewInput,
)

router = APIRouter(prefix="/places", tags=["places"], responses=problems(401, 422, 429, 503))

SessionToken = Annotated[
    str | None,
    Query(
        pattern=r"^[A-Za-z0-9_-]{1,36}$",
        description="A new UUID per search. Send it with every keystroke and the final details "
        "call, then discard it. Google bills the search as one session.",
    ),
]


@router.get(
    "/autocomplete",
    summary="Suggest places",
    dependencies=[Depends(rate_limit(Group.AUTOCOMPLETE)), Depends(no_store)],
    responses=problems(502),
)
async def autocomplete(
    resources: ResourcesDep,
    usage: UsageDep,
    q: Annotated[Text, Query(min_length=2, max_length=100)],
    lat: Annotated[Latitude | None, Query()] = None,
    lng: Annotated[Longitude | None, Query()] = None,
    session_token: SessionToken = None,
    language: Language = "en",
) -> AutocompleteResponse:
    """Complete a typed query with places in Sri Lanka, preferring those near a position."""
    if (lat is None) != (lng is None):
        raise UnprocessableError("Send lat and lng together.")
    near = (lat, lng) if lat is not None and lng is not None else None
    return await resources.places.autocomplete(
        q, usage, near=near, session_token=session_token, language=language
    )


@router.get(
    "/{google_place_id}",
    summary="Read place details",
    dependencies=[Depends(rate_limit(Group.PLACE_DETAILS)), Depends(no_store)],
    responses=problems(404, 502),
)
async def place_details(
    resources: ResourcesDep,
    usage: UsageDep,
    google_place_id: Annotated[GooglePlaceId, Path()],
    session_token: SessionToken = None,
    language: Language = "en",
) -> PlaceDetails:
    """Return the name, address and position of a suggestion."""
    return await resources.places.details(
        google_place_id, usage, session_token=session_token, language=language
    )


@router.post(
    "/{place_id}/reviews",
    summary="Review a curated place",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit(Group.WRITES))],
    responses=problems(404, 409),
)
async def create_review(
    place_id: uuid.UUID, review: ReviewInput, resources: ResourcesDep, user: CurrentUser
) -> Review:
    """Store a rating with optional text. Each user can review a place once."""
    return await resources.discover.add_review(place_id, user.id, review)
