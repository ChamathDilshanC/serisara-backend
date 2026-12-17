"""
Module: test_cache.py

Description:
    Cache keys, lifetimes and degradation.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import httpx
import pytest
from pydantic import BaseModel

from app.core.cache import Cache, cache_key, round_coordinate
from app.core.redis import RedisGuard


class Item(BaseModel):
    name: str


@pytest.fixture
def cache(redis):
    return Cache(RedisGuard(redis, timeout_s=0.05))


def test_key_ignores_argument_order_but_not_values():
    assert cache_key("n", a=1, b=[1, 2]) == cache_key("n", b=[1, 2], a=1)
    assert cache_key("n", a=1, b=[1, 2]) != cache_key("n", a=1, b=[2, 1])
    assert cache_key("n", a=1) != cache_key("m", a=1)


def test_key_is_stable_between_releases():
    """A changed hash would silently empty the cache on deploy."""
    assert cache_key("routes", lat=6.9271) == (
        "cache:v1:routes:66494fbea62696cb279955648a389cbcb6327a87"
    )


def test_key_hides_its_parts():
    assert "secret beach" not in cache_key("autocomplete", text="secret beach")


def test_coordinates_round_to_eleven_metres():
    assert round_coordinate(6.92714) == round_coordinate(6.92706) == 6.9271
    assert round_coordinate(6.92716) == 6.9272


async def test_round_trip_with_lifetime(cache, redis):
    assert await cache.get("cache:v1:t:k", Item) is None
    await cache.set("cache:v1:t:k", Item(name="කඳු"), 60)
    assert await cache.get("cache:v1:t:k", Item) == Item(name="කඳු")
    assert redis.expiry["cache:v1:t:k"] == 60


async def test_zero_lifetime_stores_nothing(cache, redis):
    await cache.set("cache:v1:t:k", Item(name="x"), 0)
    assert redis.data == {}


async def test_outdated_entry_is_a_miss(cache, redis):
    redis.data["cache:v1:t:k"] = '{"old": 1}'
    assert await cache.get("cache:v1:t:k", Item) is None


async def test_outage_is_a_miss_and_not_an_error(cache, redis):
    redis.error = httpx.ConnectError("down")
    await cache.set("cache:v1:t:k", Item(name="x"), 60)
    assert await cache.get("cache:v1:t:k", Item) is None


async def test_slow_redis_is_abandoned(cache, redis):
    redis.delay_s = 5
    assert await cache.get("cache:v1:t:k", Item) is None
