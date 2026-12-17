"""
Module: fakes.py

Description:
    In-memory stand-ins for network services used by unit and API tests.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import math
from contextlib import asynccontextmanager
from fnmatch import fnmatchcase
from typing import Any

from upstash_ratelimit import FixedWindow, SlidingWindow


class FakeRedis:
    """The subset of the Upstash client this service uses, kept in a dict."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.expiry: dict[str, int] = {}
        self.error: Exception | None = None
        self.delay_s = 0.0

    async def _enter(self) -> None:
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.error:
            raise self.error

    async def ping(self) -> str:
        await self._enter()
        return "PONG"

    async def get(self, key: str) -> str | None:
        await self._enter()
        return self.data.get(key)

    async def set(self, key: str, value: str, *, ex: int) -> bool:
        await self._enter()
        self.data[key] = value
        self.expiry[key] = ex
        return True

    async def eval(self, script: str, keys: list[str], args: list[int]) -> int:
        """Re-implement the two limiter scripts; tests/redis runs the real ones."""
        await self._enter()
        if script == FixedWindow.SCRIPT:
            self.data[keys[0]] = self.data.get(keys[0], 0) + args[1]
            return self.data[keys[0]]
        assert script == SlidingWindow.SCRIPT
        tokens, now, window, rate = args
        previous = math.floor((1 - now % window / window) * self.data.get(keys[1], 0))
        current = self.data.get(keys[0], 0)
        if previous + current >= tokens:
            return -1
        self.data[keys[0]] = current + rate
        return tokens - (current + rate + previous)

    async def scan(self, cursor: int, *, match: str, count: int) -> tuple[int, list[str]]:
        """Return an empty first page, as Redis may, so that callers must follow the cursor."""
        await self._enter()
        found = [key for key in self.data if fnmatchcase(key, match)]
        return (1, []) if cursor == 0 else (0, found)

    async def delete(self, *keys: str) -> int:
        await self._enter()
        return sum(self.data.pop(key, None) is not None for key in keys)

    async def close(self) -> None:
        return None


class FakeDatabase:
    """A database that can be told to fail. Query behaviour is covered by tests/db."""

    def __init__(self) -> None:
        self.error: Exception | None = None
        self.connection: Any = None

    @asynccontextmanager
    async def transaction(self, *, readonly: bool = False):
        if self.error:
            raise self.error
        yield self.connection

    async def ping(self) -> None:
        if self.error:
            raise self.error
