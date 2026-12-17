"""
Module: cache.py

Description:
    Shared cache in Redis for Serisara's own data. A cache problem never fails a
    request: reads become misses and writes are dropped.

    Content from Google must never be stored here, because its terms forbid it. See
    docs/ADR/0002-google-maps-terms-compliance.md.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import hashlib
import json
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.logging import get_logger
from app.core.metrics import count
from app.core.redis import RedisGuard, RedisUnavailableError

logger = get_logger(__name__)

# Raise this when a cached model changes in an incompatible way.
_KEY_VERSION = "v1"


def round_coordinate(value: float) -> float:
    """Round to 4 decimals, about 11 m, so nearby requests share a cache entry."""
    return round(value, 4)


def cache_key(namespace: str, **parts: Any) -> str:
    """Build a key that depends only on the values, not on their order or formatting.

    The parts are hashed: keys stay short, and locations or search text are not readable
    in Redis key listings.
    """
    canonical = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:40]
    return f"cache:{_KEY_VERSION}:{namespace}:{digest}"


class Cache:
    """Stores Pydantic models as JSON with a lifetime."""

    def __init__(self, guard: RedisGuard) -> None:
        """Use a guarded Redis client."""
        self._guard = guard

    async def get[M: BaseModel](self, key: str, model: type[M]) -> M | None:
        """Return the cached model, or None on a miss, an outage or an outdated entry."""
        value = await self._read(key, model)
        count("cache_misses" if value is None else "cache_hits")
        return value

    async def _read[M: BaseModel](self, key: str, model: type[M]) -> M | None:
        try:
            raw = await self._guard.run(lambda: self._guard.client.get(key))
        except RedisUnavailableError:
            return None
        if raw is None:
            return None
        try:
            return model.model_validate_json(raw)
        except ValidationError:
            logger.warning("cache.entry_invalid", namespace=key.split(":")[2])
            return None

    async def set(self, key: str, value: BaseModel, ttl_s: int) -> None:
        """Store a model for ``ttl_s`` seconds. A lifetime of zero disables caching."""
        if ttl_s <= 0:
            return
        payload = value.model_dump_json()
        try:
            await self._guard.run(lambda: self._guard.client.set(key, payload, ex=ttl_s))
        except RedisUnavailableError:
            return

    async def delete(self, keys: Sequence[str]) -> None:
        """Remove entries. During an outage they stay until their lifetime ends."""
        if not keys:
            return
        try:
            await self._guard.run(lambda: self._guard.client.delete(*keys))
        except RedisUnavailableError:
            return
