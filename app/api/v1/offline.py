"""
Module: offline.py

Description:
    Downloadable guide packs: curated places, tips and photos, never map tiles.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status

from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.schemas.offline import OfflineBundle, OfflineRegion, OfflineRegions

router = APIRouter(
    prefix="/offline",
    tags=["offline"],
    dependencies=[Depends(rate_limit(Group.DEFAULT))],
    responses=problems(401, 422, 429, 503),
)

# Private: the answers need sign-in, and bundles contain signed links.
_LIST_CACHE = "private, max-age=300"
_BUNDLE_CACHE = "private, max-age=3600"


@router.get("/regions", summary="List guide packs")
async def list_regions(resources: ResourcesDep, response: Response) -> OfflineRegions:
    """Return all published guide packs with their current versions."""
    response.headers["Cache-Control"] = _LIST_CACHE
    return await resources.offline.regions()


@router.get(
    "/regions/{region_id}/bundle",
    summary="Download a guide pack",
    response_model=OfflineBundle,
    responses={
        **problems(404),
        status.HTTP_304_NOT_MODIFIED: {"description": "The stored version is current."},
    },
)
async def download_bundle(
    region_id: uuid.UUID,
    resources: ResourcesDep,
    response: Response,
    if_none_match: Annotated[str | None, Header(max_length=500)] = None,
) -> OfflineBundle | Response:
    """Return places, tips and signed photo links, or 304 if the version is unchanged."""
    region = await resources.offline.region(region_id)
    headers = {"ETag": _etag(region), "Cache-Control": _BUNDLE_CACHE}
    if if_none_match and _matches(if_none_match, headers["ETag"]):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    bundle = await resources.offline.bundle(region)
    response.headers.update(headers)
    return bundle


def _etag(region: OfflineRegion) -> str:
    """Return a weak tag: equal versions have equal content but freshly signed links."""
    return f'W/"{region.id}-v{region.version}"'


def _matches(if_none_match: str, etag: str) -> bool:
    """Compare weakly, as RFC 9110 requires for If-None-Match."""
    opaque = etag.removeprefix("W/")
    tags = [tag.strip().removeprefix("W/") for tag in if_none_match.split(",")]
    return "*" in tags or opaque in tags
