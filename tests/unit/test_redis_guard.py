"""
Module: test_redis_guard.py

Description:
    Failure handling around Redis.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import httpx
import pytest

from app.core import redis as module
from app.core.redis import RedisGuard, RedisUnavailableError


async def test_repeated_failures_pause_calls_and_then_recover(redis, monkeypatch):
    now = 1000.0
    monkeypatch.setattr(module.time, "monotonic", lambda: now)
    guard = RedisGuard(redis, timeout_s=1)
    calls = 0

    async def operation() -> str:
        nonlocal calls
        calls += 1
        return await redis.ping()

    redis.error = httpx.ReadError("down")
    for _ in range(5):
        with pytest.raises(RedisUnavailableError):
            await guard.run(operation)
    assert calls == 3

    redis.error = None
    now += 6
    assert await guard.run(operation) == "PONG"


async def test_programming_errors_are_not_hidden(redis):
    redis.error = TypeError("bug")
    with pytest.raises(TypeError):
        await RedisGuard(redis, timeout_s=1).run(redis.ping)
