"""
Module: pool.py

Description:
    PostgreSQL access through the Supabase transaction pooler.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import asyncpg

from app.core.errors import ServiceUnavailableError
from app.core.logging import get_logger

if TYPE_CHECKING:
    from asyncpg.pool import PoolConnectionProxy

logger = get_logger(__name__)

type Connection = PoolConnectionProxy[asyncpg.Record]


class Database:
    """A small connection pool whose queries always run inside a transaction.

    asyncpg prepares and executes a statement in separate round trips. Behind a
    transaction pooler those can reach different server connections unless a
    transaction pins one, so ``transaction`` is the only way to get a connection.
    """

    def __init__(self, dsn: str, *, max_size: int, timeout_s: float) -> None:
        """Store the configuration. No connection is opened yet."""
        self._dsn = dsn
        self._max_size = max_size
        self._timeout_s = timeout_s
        self._pool: asyncpg.Pool[asyncpg.Record] | None = None

    async def open(self) -> None:
        """Create the pool without connecting, so a cold start is not delayed."""
        self._pool = await asyncpg.create_pool(
            self._dsn,
            min_size=0,
            max_size=self._max_size,
            timeout=self._timeout_s,
            command_timeout=self._timeout_s,
            # Named prepared statements do not survive transaction pooling.
            statement_cache_size=0,
        )

    async def close(self) -> None:
        """Close all connections."""
        if self._pool is not None:
            await self._pool.close()

    @asynccontextmanager
    async def transaction(self, *, readonly: bool = False) -> AsyncIterator[Connection]:
        """Yield a connection inside a transaction that commits on success.

        Raises:
            ServiceUnavailableError: If no connection can be obtained in time.
        """
        if self._pool is None:
            raise RuntimeError("Database.open() has not been called")
        try:
            connection = await self._pool.acquire(timeout=self._timeout_s)
        except (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError) as error:
            logger.error("database.unavailable", error=type(error).__name__)
            raise ServiceUnavailableError(
                "The database is unavailable. Try again shortly.", code="database_unavailable"
            ) from error
        try:
            async with connection.transaction(readonly=readonly):
                yield connection
        finally:
            await self._pool.release(connection)

    async def ping(self) -> None:
        """Run a trivial query to prove the database answers."""
        async with self.transaction(readonly=True) as connection:
            await connection.execute("select 1")
