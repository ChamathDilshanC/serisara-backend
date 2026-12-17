"""
Module: redis.py

Description:
    Redis access for rate limits and cache. Upstash is reached over HTTP, so no
    connection pool has to be shared between serverless instances.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import time
from collections.abc import Awaitable, Callable

import httpx
from upstash_redis.asyncio import Redis
from upstash_redis.errors import UpstashError

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Stop waiting for the full timeout on every request while Redis is clearly down.
_FAILURES_BEFORE_PAUSE = 3
_PAUSE_S = 5.0


class RedisUnavailableError(Exception):
    """Redis did not answer correctly in time. Callers decide how to degrade."""


class EmulatorRedis(Redis):
    """Client for the local stand-in in ``compose.yaml``.

    The limiter scripts start with a flag that only Upstash knows, and plain Redis refuses
    to run them. Dropping that line does not change what the scripts do.
    """

    async def eval(
        self, script: str, keys: list[str] | None = None, args: list[str] | None = None
    ) -> object:
        """Run a script without its Upstash-only first line."""
        if script.startswith("#!lua"):
            script = script.split("\n", 1)[1]
        return await super().eval(script, keys=keys, args=args)


def create_redis(settings: Settings) -> Redis:
    """Create the Upstash client.

    The library has no request timeout and waits three seconds between retries by
    default. Retries are disabled here and ``RedisGuard`` applies the timeout.
    """
    client = EmulatorRedis if settings.upstash_emulator else Redis
    return client(
        url=str(settings.upstash_redis_rest_url).rstrip("/"),
        token=settings.upstash_redis_rest_token.get_secret_value(),
        rest_retries=0,
        allow_telemetry=False,
    )


class RedisGuard:
    """Runs Redis operations with a timeout and turns every failure into one error type.

    After several failures in a row, calls fail immediately for a few seconds. This state
    is per instance on purpose: it is only a latency optimisation.
    """

    def __init__(self, client: Redis, timeout_s: float) -> None:
        """Wrap a client with a timeout in seconds per operation."""
        self.client = client
        self._timeout_s = timeout_s
        self._failures = 0
        self._paused_until = 0.0

    async def run[T](self, operation: Callable[[], Awaitable[T]]) -> T:
        """Run one operation.

        Raises:
            RedisUnavailableError: If it fails, times out, or Redis is being avoided.
        """
        if time.monotonic() < self._paused_until:
            raise RedisUnavailableError
        try:
            async with asyncio.timeout(self._timeout_s):
                result = await operation()
        # ValueError and KeyError: a proxy or outage page instead of the expected JSON.
        except (TimeoutError, httpx.HTTPError, UpstashError, ValueError, KeyError) as error:
            self._failures += 1
            if self._failures >= _FAILURES_BEFORE_PAUSE:
                self._paused_until = time.monotonic() + _PAUSE_S
                self._failures = 0
            # Upstash reports refused commands and quota problems as text without user data.
            reason = str(error)[:200] if isinstance(error, UpstashError) else None
            logger.warning("redis.failed", error=type(error).__name__, reason=reason)
            raise RedisUnavailableError from error
        self._failures = 0
        return result
