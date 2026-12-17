"""
Module: conftest.py

Description:
    Fixtures for tests against a real local Supabase database. They are skipped
    unless TEST_DATABASE_URL is set. Every test runs in a transaction that is
    rolled back, so tests never see each other's rows.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json
import os
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import asyncpg
import pytest

DSN = os.environ.get("TEST_DATABASE_URL")


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/db" in item.path.as_posix() and not DSN:
            item.add_marker(pytest.mark.skip(reason="TEST_DATABASE_URL is not set"))


@dataclass
class Sandbox:
    """One rolled-back transaction, with helpers to act as different callers."""

    connection: asyncpg.Connection

    async def add_user(self, **metadata: str) -> uuid.UUID:
        user_id = uuid.uuid4()
        await self.connection.execute(
            "insert into auth.users (id, email, raw_user_meta_data) values ($1, $2, $3::jsonb)",
            user_id,
            f"{user_id}@example.test",
            json.dumps(metadata),
        )
        return user_id

    async def add_place(
        self, name="Place", lat=6.9, lng=80.5, status="published", gem=True, category="beach"
    ) -> uuid.UUID:
        return await self.connection.fetchval(
            """
            insert into public.places (name, category_id, location, status, is_hidden_gem)
            select $1, id, extensions.st_point($3, $2)::extensions.geography, $4, $5
            from public.categories where slug = $6 returning id
            """,
            name,
            lat,
            lng,
            status,
            gem,
            category,
        )

    async def add_trip(self, user_id: uuid.UUID, public=False, stops=0) -> uuid.UUID:
        trip_id = await self.connection.fetchval(
            "insert into public.trips (user_id, title, is_public) "
            "values ($1, 'T', $2) returning id",
            user_id,
            public,
        )
        for position in range(stops):
            await self.add_stop(trip_id, position)
        return trip_id

    async def add_stop(self, trip_id: uuid.UUID, position: int) -> None:
        await self.connection.execute(
            """
            insert into public.trip_stops (trip_id, position, label, location)
            values ($1, $2, 'Stop', extensions.st_point(80.5, 6.9)::extensions.geography)
            """,
            trip_id,
            position,
        )

    async def become(self, user_id: uuid.UUID | None, *, admin: bool = False) -> None:
        """Switch to the anon role (None) or to a signed-in user, as PostgREST does."""
        claims = {"role": "authenticated", "sub": str(user_id)} if user_id else {"role": "anon"}
        if admin:
            claims["app_metadata"] = {"role": "admin"}
        await self.connection.execute("reset role")
        await self.connection.execute(
            "select set_config('request.jwt.claims', $1, true)", json.dumps(claims)
        )
        await self.connection.execute(f"set local role {claims['role']}")

    async def become_backend(self) -> None:
        await self.connection.execute("reset role")

    async def rejects(self, error: type[Exception], query: str, *args: object) -> None:
        """Assert that a statement fails, and keep the outer transaction usable."""
        with pytest.raises(error):
            async with self.connection.transaction():
                await self.connection.execute(query, *args)


@pytest.fixture
async def sandbox() -> AsyncIterator[Sandbox]:
    connection = await asyncpg.connect(DSN)
    transaction = connection.transaction()
    await transaction.start()
    try:
        yield Sandbox(connection)
    finally:
        await transaction.rollback()
        await connection.close()
