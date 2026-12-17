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
from dataclasses import dataclass

import asyncpg

from app.db.pool import Connection


@dataclass(frozen=True, slots=True)
class RouteInputs:
    """Everything stored with a trip that determines its route."""

    trip: asyncpg.Record
    stops: list[asyncpg.Record]


async def fetch_trip_owner(connection: Connection, trip_id: uuid.UUID) -> uuid.UUID | None:
    """Return the owner of a trip, or None if the trip does not exist."""
    owner: uuid.UUID | None = await connection.fetchval(
        "select user_id from public.trips where id = $1", trip_id
    )
    return owner


async def fetch_route_inputs(connection: Connection, trip_id: uuid.UUID) -> RouteInputs | None:
    """Return the trip fields and ordered stops, or None if the trip does not exist."""
    trip = await connection.fetchrow(
        "select travel_mode, depart_at, options::text as options from public.trips where id = $1",
        trip_id,
    )
    if trip is None:
        return None
    stops = await connection.fetch(
        """
        select extensions.st_y(location::extensions.geometry) as lat,
          extensions.st_x(location::extensions.geometry) as lng,
          dwell_minutes
        from public.trip_stops where trip_id = $1 order by position
        """,
        trip_id,
    )
    return RouteInputs(trip=trip, stops=stops)


async def lock_trip(connection: Connection, trip_id: uuid.UUID) -> None:
    """Serialize changes to one trip until the transaction ends."""
    await connection.execute("select 1 from public.trips where id = $1 for update", trip_id)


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
