"""
Module: explore.py

Description:
    Places to visit around a point. Guests get our own places, signed-in users also those of
    the map provider.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import OptionalUsageDep, no_store
from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.schemas.common import Language, Latitude, Longitude
from app.schemas.explore import ExploreCategory, ExploreRadius, ExploreResponse

router = APIRouter(tags=["explore"], responses=problems(422, 429, 503))


@router.get(
    "/explore",
    summary="Find places to visit around a point",
    dependencies=[Depends(rate_limit(Group.EXPLORE)), Depends(no_store)],
)
async def explore(
    resources: ResourcesDep,
    usage: OptionalUsageDep,
    lat: Annotated[Latitude, Query()],
    lng: Annotated[Longitude, Query()],
    radius_km: ExploreRadius = ExploreRadius.KM_10,
    category: ExploreCategory | None = None,
    language: Language = "en",
) -> ExploreResponse:
    """Return our own places, and those of the map provider that we do not have ourselves.

    ``provider_status`` tells why the second list is empty if it is not ``ok``.
    """
    return await resources.explore.explore(
        lat, lng, radius_km, category, language=language, usage=usage
    )
