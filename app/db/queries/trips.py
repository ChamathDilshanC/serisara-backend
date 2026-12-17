"""
Module: trips.py

Description:
    SQL for trips. The backend role bypasses row level security, so callers must
    check the owner these queries return.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple

import asyncpg

from app.db.pool import Connection

_SUMMARY = """
  t.id, t.user_id, t.title, t.travel_mode, t.depart_at, t.options::text as options, t.is_public,
  t.created_at, t.updated_at,
  (select count(*)::int from public.trip_stops s where s.trip_id = t.id) as stop_count
"""


class StopRow(NamedTuple):
    """A stop to store."""

    label: str
    lat: float
    lng: float
    google_place_id: str | None
    place_id: uuid.UUID | None
    dwell_minutes: int


@dataclass(frozen=True, slots=True)
class RouteInputs:
    """Everything stored with a trip that determines its route."""

    trip: asyncpg.Record
    stops: list[asyncpg.Record]


async def fetch_trip_owner(
    connection: Connection, trip_id: uuid.UUID, *, lock: bool = False
) -> uuid.UUID | None:
    """Return the owner of a trip, or None if it does not exist.

    With ``lock``, other changes to the trip wait until this transaction ends.
    """
    query = "select user_id from public.trips where id = $1"
    owner: uuid.UUID | None = await connection.fetchval(
        f"{query} for update" if lock else query, trip_id
    )
    return owner


async def fetch_trips(
    connection: Connection,
    user_id: uuid.UUID,
    after: tuple[datetime, uuid.UUID] | None,
    limit: int,
) -> list[asyncpg.Record]:
    """Return a user's trips, the most recently changed first, after a position."""
    updated_at, trip_id = after or (None, None)
    return await connection.fetch(
        f"""
        select {_SUMMARY} from public.trips t
        where t.user_id = $1
          and ($2::timestamptz is null or (t.updated_at, t.id) < ($2, $3::uuid))
        order by t.updated_at desc, t.id desc limit $4
        """,  # noqa: S608  # constant columns
        user_id,
        updated_at,
        trip_id,
        limit,
    )


async def fetch_trip(connection: Connection, trip_id: uuid.UUID) -> asyncpg.Record | None:
    """Return one trip with its owner."""
    return await connection.fetchrow(
        f"select {_SUMMARY} from public.trips t where t.id = $1",  # noqa: S608  # constant columns
        trip_id,
    )


async def fetch_stops(connection: Connection, trip_id: uuid.UUID) -> list[asyncpg.Record]:
    """Return a trip's stops in order. A check constraint allows at most 10."""
    return await connection.fetch(
        """
        select id, position, label, google_place_id, place_id, dwell_minutes,
          extensions.st_y(location::extensions.geometry) as lat,
          extensions.st_x(location::extensions.geometry) as lng
        from public.trip_stops where trip_id = $1 order by position
        """,
        trip_id,
    )


async def fetch_route(connection: Connection, trip_id: uuid.UUID) -> asyncpg.Record | None:
    """Return the saved route of a trip."""
    return await connection.fetchrow(
        """
        select provider, polyline, distance_m, duration_s, static_duration_s,
          legs::text as legs, computed_at
        from public.trip_routes where trip_id = $1
        """,
        trip_id,
    )


async def fetch_route_inputs(connection: Connection, trip_id: uuid.UUID) -> RouteInputs | None:
    """Return the trip fields and ordered stops, or None if the trip does not exist."""
    trip = await connection.fetchrow(
        "select travel_mode, depart_at, options::text as options from public.trips where id = $1",
        trip_id,
    )
    if trip is None:
        return None
    return RouteInputs(trip=trip, stops=await fetch_stops(connection, trip_id))


async def insert_trip(
    connection: Connection,
    trip_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    title: str,
    travel_mode: str,
    depart_at: datetime | None,
    options_json: str,
    is_public: bool,
) -> bool:
    """Store a trip. Return False if the ID is already taken."""
    inserted = await connection.fetchval(
        """
        insert into public.trips (id, user_id, title, travel_mode, depart_at, options, is_public)
        values ($1, $2, $3, $4, $5, $6::jsonb, $7)
        on conflict (id) do nothing returning true
        """,
        trip_id,
        user_id,
        title,
        travel_mode,
        depart_at,
        options_json,
        is_public,
    )
    return inserted is not None


async def insert_stops(
    connection: Connection, trip_id: uuid.UUID, stops: Sequence[StopRow]
) -> None:
    """Store stops in the given order with one statement."""
    await connection.execute(
        """
        insert into public.trip_stops
          (trip_id, position, label, location, google_place_id, place_id, dwell_minutes)
        select $1, s.ordinal - 1, s.label,
          extensions.st_point(s.lng, s.lat)::extensions.geography,
          s.google_place_id, s.place_id, s.dwell_minutes
        from unnest($2::text[], $3::float8[], $4::float8[], $5::text[], $6::uuid[], $7::int[])
          with ordinality as s (label, lat, lng, google_place_id, place_id, dwell_minutes, ordinal)
        """,
        trip_id,
        [stop.label for stop in stops],
        [stop.lat for stop in stops],
        [stop.lng for stop in stops],
        [stop.google_place_id for stop in stops],
        [stop.place_id for stop in stops],
        [stop.dwell_minutes for stop in stops],
    )


async def delete_stops(connection: Connection, trip_id: uuid.UUID) -> None:
    """Remove all stops of a trip."""
    await connection.execute("delete from public.trip_stops where trip_id = $1", trip_id)


async def update_trip(
    connection: Connection,
    trip_id: uuid.UUID,
    *,
    title: str | None = None,
    travel_mode: str | None = None,
    set_depart_at: bool = False,
    depart_at: datetime | None = None,
    options_json: str | None = None,
    is_public: bool | None = None,
) -> None:
    """Change the given fields; None keeps a value. A trigger always renews ``updated_at``."""
    await connection.execute(
        """
        update public.trips set
          title = coalesce($2, title),
          travel_mode = coalesce($3, travel_mode),
          depart_at = case when $4 then $5 else depart_at end,
          options = coalesce($6::jsonb, options),
          is_public = coalesce($7, is_public)
        where id = $1
        """,
        trip_id,
        title,
        travel_mode,
        set_depart_at,
        depart_at,
        options_json,
        is_public,
    )


async def delete_trip(connection: Connection, trip_id: uuid.UUID) -> None:
    """Delete a trip. Stops and route go with it."""
    await connection.execute("delete from public.trips where id = $1", trip_id)


async def delete_route(connection: Connection, trip_id: uuid.UUID) -> None:
    """Remove a saved route that no longer fits its trip."""
    await connection.execute("delete from public.trip_routes where trip_id = $1", trip_id)


async def upsert_route(
    connection: Connection,
    trip_id: uuid.UUID,
    *,
    provider: str,
    polyline: str,
    distance_m: int,
    duration_s: int,
    static_duration_s: int,
    legs_json: str,
) -> None:
    """Store the route of a trip, replacing an earlier one."""
    await connection.execute(
        """
        insert into public.trip_routes
          (trip_id, provider, polyline, distance_m, duration_s, static_duration_s, legs)
        values ($1, $2, $3, $4, $5, $6, $7::jsonb)
        on conflict (trip_id) do update set
          provider = excluded.provider, polyline = excluded.polyline,
          distance_m = excluded.distance_m, duration_s = excluded.duration_s,
          static_duration_s = excluded.static_duration_s, legs = excluded.legs,
          computed_at = now()
        """,
        trip_id,
        provider,
        polyline,
        distance_m,
        duration_s,
        static_duration_s,
        legs_json,
    )
