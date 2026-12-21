"""
Module: test_remove_google_stops.py

Description:
    The migration that removes positions from Google must stop if any are left, because it cannot
    know what should happen to them.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from pathlib import Path

import asyncpg

MIGRATION = Path("supabase/migrations/20261221130000_remove_google_stops.sql").read_text(
    encoding="utf-8"
)

# The parts of the earlier schema that the migration removes.
EARLIER_SCHEMA = """
alter table public.trip_stops
  add column google_place_id text,
  add column coords_source text not null default 'user',
  add column coords_fetched_at timestamptz,
  alter column location drop not null;
create function public.purge_google_coordinates() returns integer
  language sql set search_path = '' as 'select 0';
select cron.schedule('purge-google-coordinates', '15 20 * * *', 'select 1');
"""


async def _columns(sandbox):
    rows = await sandbox.connection.fetch(
        "select column_name, is_nullable from information_schema.columns "
        "where table_schema = 'public' and table_name = 'trip_stops'"
    )
    return {row["column_name"]: row["is_nullable"] for row in rows}


async def test_migration_refuses_to_drop_google_stops(sandbox):
    trip = await sandbox.add_trip(await sandbox.add_user(), stops=2)
    final = await _columns(sandbox)
    await sandbox.connection.execute(EARLIER_SCHEMA)

    for change in ("coords_source = 'google'", "coords_source = 'user', location = null"):
        await sandbox.connection.execute(
            f"update public.trip_stops set {change} "  # noqa: S608  # constant
            "where trip_id = $1 and position = 1",
            trip,
        )
        await sandbox.rejects(asyncpg.RaiseError, MIGRATION)

    await sandbox.connection.execute("delete from public.trip_stops where position = 1")
    await sandbox.connection.execute(MIGRATION)
    assert await _columns(sandbox) == final
    left = await sandbox.connection.fetchval(
        "select count(*) from public.trip_stops where trip_id = $1", trip
    )
    assert left == 1


async def test_nothing_from_google_is_left(sandbox):
    columns = await _columns(sandbox)
    assert not columns.keys() & {"google_place_id", "coords_source", "coords_fetched_at"}
    assert columns["location"] == "NO"
    jobs = await sandbox.connection.fetchval(
        "select count(*) from cron.job where jobname = 'purge-google-coordinates'"
    )
    assert jobs == 0
