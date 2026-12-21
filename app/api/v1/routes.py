"""
Module: routes.py

Description:
    Route computation endpoints. A request that is not cached costs credits.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from fastapi import APIRouter, Depends

from app.api.deps import UsageDep, no_store
from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.schemas.routes import ComputeRoutesRequest, ComputeRoutesResponse

router = APIRouter(
    prefix="/routes",
    tags=["routes"],
    dependencies=[Depends(rate_limit(Group.ROUTES)), Depends(no_store)],
    responses=problems(401, 422, 429, 502, 503),
)


@router.post("/compute", summary="Compute a route", responses=problems(404))
async def compute_routes(
    request: ComputeRoutesRequest, resources: ResourcesDep, usage: UsageDep
) -> ComputeRoutesResponse:
    """Return one route with an arrival time per stop, estimated without live traffic."""
    return await resources.routing.compute(request, usage)
