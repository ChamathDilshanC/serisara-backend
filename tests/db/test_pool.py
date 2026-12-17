"""
Module: test_pool.py

Description:
    The connection pool against a real server.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncpg
import pytest

from app.db.pool import Database
from tests.db.conftest import DSN


@pytest.fixture
async def database():
    db = Database(DSN, max_size=2, timeout_s=5)
    await db.open()
    yield db
    await db.close()


async def _fail_after_insert(database):
    async with database.transaction() as connection:
        await connection.execute(
            "insert into public.offline_regions (name, bbox) values "
            "('pool-probe', extensions.st_makeenvelope(80, 6, 81, 7, 4326)::extensions.geography)"
        )
        await connection.execute("select 1 / 0")


async def test_error_rolls_the_transaction_back(database):
    with pytest.raises(asyncpg.DivisionByZeroError):
        await _fail_after_insert(database)
    async with database.transaction(readonly=True) as connection:
        count = "select count(*) from public.offline_regions where name = 'pool-probe'"
        assert await connection.fetchval(count) == 0


async def test_read_only_transaction_refuses_writes(database):
    with pytest.raises(asyncpg.ReadOnlySQLTransactionError):
        async with database.transaction(readonly=True) as connection:
            await connection.execute("insert into public.categories (slug) values ('x')")


async def test_ping(database):
    await database.ping()
