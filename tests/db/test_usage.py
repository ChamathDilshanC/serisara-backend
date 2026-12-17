"""
Module: test_usage.py

Description:
    Usage rows in the real table.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

from app.services.usage import UsageRecorder


async def _rows(sandbox):
    query = (
        "select user_id, provider_sku, units from public.api_usage "
        "where endpoint = 'compute' order by id"
    )
    return [tuple(row) for row in await sandbox.connection.fetch(query)]


async def test_batch_is_stored(sandbox, sandbox_db):
    user = await sandbox.add_user()
    recorder = UsageRecorder(user, "compute")
    recorder.record("routes-pro")
    recorder.record("matrix-pro", 9)
    await recorder.flush(sandbox_db)
    assert await _rows(sandbox) == [(user, "routes-pro", 1), (user, "matrix-pro", 9)]


async def test_cost_is_kept_when_the_account_is_gone(sandbox, sandbox_db):
    recorder = UsageRecorder(uuid.uuid4(), "compute")
    recorder.record("routes-pro")
    await recorder.flush(sandbox_db)
    assert await _rows(sandbox) == [(None, "routes-pro", 1)]
