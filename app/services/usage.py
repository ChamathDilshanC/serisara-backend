"""
Module: usage.py

Description:
    Records billable provider calls for cost tracking without delaying responses.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

import asyncpg

from app.core.errors import ServiceUnavailableError
from app.core.logging import get_logger
from app.db.pool import Database
from app.db.queries.usage import insert_usage

logger = get_logger(__name__)


class UsageRecorder:
    """Collects the billable calls of one request and writes them in one batch."""

    def __init__(self, user_id: uuid.UUID, endpoint: str) -> None:
        """Start an empty record for a caller and an endpoint name."""
        self._user_id = user_id
        self._endpoint = endpoint
        self._events: list[tuple[str, int]] = []

    def record(self, sku: str, units: int = 1) -> None:
        """Note a successful billable call. ``units`` is the number of billed elements."""
        self._events.append((sku, units))

    async def flush(self, db: Database) -> None:
        """Write the collected calls.

        A failure is logged, not raised: the user already has the response. The log line
        keeps the SKUs, so the cost can still be reconstructed.
        """
        if not self._events:
            return
        try:
            try:
                await self._insert(db, self._user_id)
            except asyncpg.ForeignKeyViolationError:
                # The account was deleted while its token is still valid.
                await self._insert(db, None)
        except (asyncpg.PostgresError, ServiceUnavailableError, OSError, TimeoutError) as error:
            logger.error(
                "usage.write_failed",
                error=type(error).__name__,
                endpoint=self._endpoint,
                events=self._events,
            )

    async def _insert(self, db: Database, user_id: uuid.UUID | None) -> None:
        async with db.transaction() as connection:
            await insert_usage(connection, user_id, self._endpoint, self._events)
