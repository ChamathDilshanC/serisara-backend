"""
Module: test_real_redis.py

Description:
    The limiter and cache against a real Redis behind an Upstash-compatible
    proxy. Skipped unless TEST_UPSTASH_URL is set (see compose.yaml).

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import asyncio
import os
import uuid

import pytest
from pydantic import BaseModel, HttpUrl

from app.core.cache import Cache, cache_key
from app.core.errors import ProviderQuotaError, RateLimitedError
from app.core.ratelimit import CreditBudget, Group, RateLimiter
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


async def test_concurrent_calls_cannot_exceed_the_credits(guard, settings):
    limits = {"geoapify_credits_per_user_per_day": 10, "geoapify_credits_per_day": 10_000_000}
    budget = CreditBudget(guard, settings.model_copy(update=limits))
    user = uuid.uuid4()
    results = await asyncio.gather(
        *(budget.spend(user, 3) for _ in range(8)), return_exceptions=True
    )
    assert results.count(None) == 3
    assert sum(isinstance(result, RateLimitedError) for result in results) == 5


async def test_the_shared_credits_stop_everyone(guard, settings):
    budget = CreditBudget(guard, settings.model_copy(update={"geoapify_credits_per_day": 1}))
    with pytest.raises(ProviderQuotaError):
        await budget.spend(uuid.uuid4(), 2)


async def test_counters_of_a_deleted_user_are_removed(guard, settings):
    limiter = RateLimiter(guard, settings)
    gone, other = (User(id=uuid.uuid4(), role="authenticated") for _ in range(2))
    email = f"{gone.id}@example.test"
    budget = CreditBudget(guard, settings)
    for user in (gone, other):
        await limiter.check(Group.ROUTES, user, "ip")
        await budget.spend(user.id, 1)
    await limiter.check(Group.DELETION, None, "192.0.2.1", email=email)

    async def keys(match: str) -> list[str]:
        found, cursor = [], None
        while cursor != 0:
            cursor, page = await guard.client.scan(cursor or 0, match=match)
            found += page
        return found

    assert len(await keys(f"rl:*:{gone.id}:*")) == 2
    emails_before = len(await keys("rl:deletion:*"))
    await limiter.forget(gone.id, email)
    assert await keys(f"rl:*:{gone.id}:*") == []
    assert len(await keys("rl:deletion:*")) == emails_before - 1
    assert len(await keys(f"rl:*:{other.id}:*")) == 2


async def test_cache_round_trip_and_expiry(guard):
    cache, key = Cache(guard), cache_key("test", id=uuid.uuid4().hex)
    await cache.set(key, Item(name="x"), 60)
    await cache.delete([key])
    assert await cache.get(key, Item) is None
    await cache.set(key, Item(name="නුවර"), 1)
    assert await cache.get(key, Item) == Item(name="නුවර")
    await asyncio.sleep(1.3)
    assert await cache.get(key, Item) is None
