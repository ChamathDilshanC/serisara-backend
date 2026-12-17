"""
Module: routes.py

Description:
    Route computation endpoints. Every request causes a paid provider call.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from fastapi import APIRouter, Depends

from app.api.deps import UsageDep, no_store
from app.api.resources import ResourcesDep
from app.core.errors import problems
from app.core.ratelimit import Group, rate_limit
from app.schemas.routes import (
    ComputeRoutesRequest,
    ComputeRoutesResponse,
    MatrixRequest,
    MatrixResponse,
)

router = APIRouter(
    prefix="/routes",
    tags=["routes"],
    dependencies=[Depends(rate_limit(Group.ROUTES)), Depends(no_store)],
    responses=problems(401, 422, 429, 502, 503),
)


@router.post("/compute", summary="Compute ranked routes", responses=problems(404))
async def compute_routes(
    request: ComputeRoutesRequest, resources: ResourcesDep, usage: UsageDep
) -> ComputeRoutesResponse:
    """Return up to three routes with traffic, delays and an arrival time per stop."""
    return await resources.routing.compute(request, usage)


@router.post("/matrix", summary="Compare travel times")
async def compute_matrix(
    request: MatrixRequest, resources: ResourcesDep, usage: UsageDep
) -> MatrixResponse:
    """Return time and distance from every origin to every destination."""
    return await resources.routing.matrix(request, usage)
