"""
Module: health.py

Description:
    Liveness and readiness endpoints for uptime monitors.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
from collections.abc import Awaitable
from typing import Literal

from fastapi import APIRouter, Response

from app.api.resources import ResourcesDep
from app.core.logging import get_logger
from app.schemas.health import Checks, Health, Readiness

router = APIRouter(prefix="/health", tags=["health"])
logger = get_logger(__name__)

_CHECK_TIMEOUT_S = 2.0


@router.get("", summary="Liveness")
async def health() -> Health:
    """Report that the process is running. Does not touch any dependency."""
    return Health()


@router.get(
    "/ready",
    summary="Readiness",
    responses={503: {"model": Readiness, "description": "A dependency is unavailable"}},
)
async def ready(resources: ResourcesDep, response: Response) -> Readiness:
    """Check the database and Redis, each with a short timeout."""
    database, redis = await asyncio.gather(
        _check("database", resources.db.ping()), _check("redis", resources.redis.ping())
    )
    healthy = database == redis == "ok"
    if not healthy:
        response.status_code = 503
    return Readiness(
        status="ok" if healthy else "error", checks=Checks(database=database, redis=redis)
    )


async def _check(name: str, probe: Awaitable[object]) -> Literal["ok", "error"]:
    try:
        async with asyncio.timeout(_CHECK_TIMEOUT_S):
            await probe
    except Exception as error:  # any failure means "not ready"; the cause goes to the log
        logger.warning("readiness.failed", dependency=name, error=type(error).__name__)
        return "error"
    return "ok"
