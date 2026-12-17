"""
Module: redis.py

Description:
    Redis client for rate limits and cache. Upstash is reached over HTTP, so no
    connection pool has to be shared between serverless instances.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from upstash_redis.asyncio import Redis

from app.core.config import Settings


def create_redis(settings: Settings) -> Redis:
    """Create the Upstash client.

    The library has no request timeout and waits three seconds between retries by
    default. Retries are disabled here, and every caller applies
    ``settings.redis_timeout_s`` with ``asyncio.timeout``.
    """
    return Redis(
        url=str(settings.upstash_redis_rest_url).rstrip("/"),
        token=settings.upstash_redis_rest_token.get_secret_value(),
        rest_retries=0,
        allow_telemetry=False,
    )
