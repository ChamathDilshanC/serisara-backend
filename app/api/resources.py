"""
Module: resources.py

Description:
    Long-lived clients shared by all requests of one process, and the lifespan
    that opens and closes them.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Request
from upstash_redis.asyncio import Redis

from app.core.config import Settings
from app.core.redis import create_redis
from app.db.pool import Database


@dataclass(frozen=True, slots=True)
class Resources:
    """Clients created once per warm instance."""

    settings: Settings
    http: httpx.AsyncClient
    redis: Redis
    db: Database


@asynccontextmanager
async def open_resources(settings: Settings) -> AsyncIterator[Resources]:
    """Create all clients and close them on exit. Opens no network connection."""
    db = Database(
        settings.database_url.get_secret_value(),
        max_size=settings.db_pool_max_size,
        timeout_s=settings.db_timeout_s,
    )
    await db.open()
    redis = create_redis(settings)
    try:
        async with httpx.AsyncClient(follow_redirects=False) as http:
            yield Resources(settings=settings, http=http, redis=redis, db=db)
    finally:
        await redis.close()
        await db.close()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """FastAPI lifespan that publishes the clients on ``app.state``."""
    async with open_resources(app.state.settings) as resources:
        app.state.resources = resources
        yield


def get_resources(request: Request) -> Resources:
    """Return the shared clients of the running application."""
    resources: Resources = request.app.state.resources
    return resources


ResourcesDep = Annotated[Resources, Depends(get_resources)]
