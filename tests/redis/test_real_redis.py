"""
Module: test_real_redis.py

Description:
    The limiter and cache against a real Redis behind an Upstash-compatible
    proxy. Skipped unless TEST_UPSTASH_URL is set (see compose.yaml).

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import os
import uuid

import pytest
from pydantic import BaseModel, HttpUrl

from app.core.cache import Cache, cache_key
from app.core.errors import RateLimitedError
from app.core.ratelimit import Group, RateLimiter
from app.core.redis import RedisGuard, create_redis
from app.core.security import User

URL = os.environ.get("TEST_UPSTASH_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_UPSTASH_URL is not set")


class Item(BaseModel):
    name: str


@pytest.fixture
async def guard(settings):
    token = type(settings.upstash_redis_rest_token)("local-development-token")
    client = create_redis(
        settings.model_copy(
            update={
                "upstash_redis_rest_url": HttpUrl(URL),
                "upstash_redis_rest_token": token,
                "upstash_emulator": True,
            }
        )
    )
    yield RedisGuard(client, timeout_s=5)
    await client.close()


async def test_concurrent_requests_cannot_exceed_the_limit(guard, settings):
    limiter = RateLimiter(guard, settings.model_copy(update={"rate_limit_routes_per_minute": 10}))
    user = User(id=uuid.uuid4(), role="authenticated")
    results = await asyncio.gather(
        *(limiter.check(Group.ROUTES, user, "ip") for _ in range(25)), return_exceptions=True
    )
    assert sum(isinstance(result, dict) for result in results) == 10
    assert sum(isinstance(result, RateLimitedError) for result in results) == 15


async def test_cache_round_trip_and_expiry(guard):
    cache, key = Cache(guard), cache_key("test", id=uuid.uuid4().hex)
    await cache.set(key, Item(name="නුවර"), 1)
    assert await cache.get(key, Item) == Item(name="නුවර")
    await asyncio.sleep(1.3)
    assert await cache.get(key, Item) is None
