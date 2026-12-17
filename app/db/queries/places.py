"""
Module: places.py

Description:
    SQL for curated places and reviews. Only published places are ever returned.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

import asyncpg

from app.db.pool import Connection

_COLUMNS = """
  id, name, description, category_slug as category, place_lat as lat, place_lng as lng,
  district, google_place_id, is_hidden_gem, photo_path, round(distance_m)::int as distance_m
"""


async def fetch_nearby(
    connection: Connection, lat: float, lng: float, radius_m: int, category: str | None
) -> list[asyncpg.Record]:
    """Return at most 50 places around a point, nearest first."""
    return await connection.fetch(
        f"select {_COLUMNS} from public.nearby_places($1, $2, $3, $4)",  # noqa: S608  # constant
        lat,
        lng,
        radius_m,
        category,
    )


async def fetch_along_route(
    connection: Connection, encoded_polyline: str, buffer_m: int
) -> list[asyncpg.Record]:
    """Return at most 50 hidden gems near a line, in travel order."""
    return await connection.fetch(
        f"select {_COLUMNS}, route_fraction "  # noqa: S608  # constant
        "from public.places_along_route($1, $2)",
        encoded_polyline,
        buffer_m,
    )


async def insert_review(
    connection: Connection, place_id: uuid.UUID, user_id: uuid.UUID, rating: int, body: str | None
) -> asyncpg.Record | None:
    """Store a review. Return None if the place does not exist or is not published."""
    return await connection.fetchrow(
        """
        insert into public.reviews (place_id, user_id, rating, body)
        select id, $2, $3, $4 from public.places where id = $1 and status = 'published'
        returning id, place_id, rating, body, created_at
        """,
        place_id,
        user_id,
        rating,
        body,
    )
