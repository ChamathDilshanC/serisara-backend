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
    connection: Connection,
    lat: float,
    lng: float,
    radius_m: int,
    category: str | None,
    sort: str,
    hidden_gems_only: bool,
) -> list[asyncpg.Record]:
    """Return at most 50 places around a point in the given order."""
    return await connection.fetch(
        f"select {_COLUMNS}, visit_minutes, rating, reviews_count "  # noqa: S608  # constant
        "from public.nearby_places($1, $2, $3, $4, $5, $6)",
        lat,
        lng,
        radius_m,
        category,
        sort,
        hidden_gems_only,
    )


async def fetch_place(connection: Connection, place_id: uuid.UUID) -> asyncpg.Record | None:
    """Return one published place. Photos and tips are JSON arrays."""
    return await connection.fetchrow(
        """
        select p.id, p.name, p.description, c.slug as category, p.district, p.google_place_id,
          p.is_hidden_gem, p.visit_minutes,
          extensions.st_y(p.location::extensions.geometry) as lat,
          extensions.st_x(p.location::extensions.geometry) as lng,
          reviewed.rating, reviewed.reviews_count,
          photos.items::text as photos, tips.items::text as tips
        from public.places p
        join public.categories c on c.id = p.category_id
        cross join lateral (
          select round(avg(rating), 1)::float8 as rating, count(*)::int as reviews_count
          from public.reviews where place_id = p.id
        ) reviewed
        cross join lateral (
          select coalesce(jsonb_agg(to_jsonb(ph)), '[]') as items from (
            select storage_path, credit from public.place_photos
            where place_id = p.id order by created_at limit 10
          ) ph
        ) photos
        cross join lateral (
          select coalesce(jsonb_agg(to_jsonb(t)), '[]') as items from (
            select body, lang, upvotes from public.place_tips
            where place_id = p.id order by upvotes desc, created_at limit 20
          ) t
        ) tips
        where p.id = $1 and p.status = 'published'
        """,
        place_id,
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
