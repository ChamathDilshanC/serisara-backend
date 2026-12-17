"""
Module: fakes.py

Description:
    In-memory stand-ins for network services used by unit and API tests.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
from contextlib import asynccontextmanager
from typing import Any


class FakeRedis:
    """The subset of the Upstash client this service uses, kept in a dict."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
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
