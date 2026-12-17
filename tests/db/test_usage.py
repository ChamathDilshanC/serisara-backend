"""
Module: test_usage.py

Description:
    Usage rows in the real table.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from contextlib import asynccontextmanager

from app.services.usage import UsageRecorder


class SandboxDatabase:
    """Runs service code inside the test's rolled-back transaction."""

    def __init__(self, connection) -> None:
        self._connection = connection

    @asynccontextmanager
    async def transaction(self, *, readonly: bool = False):
        async with self._connection.transaction():
            yield self._connection


async def _rows(sandbox):
    query = (
        "select user_id, provider_sku, units from public.api_usage "
        "where endpoint = 'compute' order by id"
    )
    return [tuple(row) for row in await sandbox.connection.fetch(query)]


async def test_batch_is_stored(sandbox):
    user = await sandbox.add_user()
    recorder = UsageRecorder(user, "compute")
    recorder.record("routes-pro")
    recorder.record("matrix-pro", 9)
    await recorder.flush(SandboxDatabase(sandbox.connection))
    assert await _rows(sandbox) == [(user, "routes-pro", 1), (user, "matrix-pro", 9)]


async def test_cost_is_kept_when_the_account_is_gone(sandbox):
    recorder = UsageRecorder(uuid.uuid4(), "compute")
    recorder.record("routes-pro")
    await recorder.flush(SandboxDatabase(sandbox.connection))
    assert await _rows(sandbox) == [(None, "routes-pro", 1)]
