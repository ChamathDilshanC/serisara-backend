"""
Module: offline.py

Description:
    SQL for guide packs. Only published regions and places are returned.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-23
"""

import uuid

import asyncpg

from app.db.pool import Connection

_REGION = """
  id, name, places_count, version, updated_at,
  array[
    extensions.st_xmin(bbox::extensions.geometry), extensions.st_ymin(bbox::extensions.geometry),
    extensions.st_xmax(bbox::extensions.geometry), extensions.st_ymax(bbox::extensions.geometry)
  ] as bbox
"""


async def fetch_regions(connection: Connection) -> list[asyncpg.Record]:
    """Return the published regions by name, at most 200."""
    return await connection.fetch(
        f"select {_REGION} from public.offline_regions "  # noqa: S608  # constant columns
        "where status = 'published' order by name limit 200"
    )


async def fetch_region(connection: Connection, region_id: uuid.UUID) -> asyncpg.Record | None:
    """Return one published region."""
    return await connection.fetchrow(
        f"select {_REGION} from public.offline_regions "  # noqa: S608  # constant columns
        "where id = $1 and status = 'published'",
        region_id,
    )


async def fetch_region_places(
    connection: Connection, region_id: uuid.UUID, limit: int
) -> list[asyncpg.Record]:
    """Return published places in a region. Photos and tips are JSON arrays.

    One query instead of two more per place.
    """
    return await connection.fetch(
        """
        select p.id, p.name, p.description, c.slug as category, p.district, p.google_place_id,
          p.is_hidden_gem, p.visit_minutes, reviewed.rating, reviewed.reviews_count,
          extensions.st_y(p.location::extensions.geometry) as lat,
          extensions.st_x(p.location::extensions.geometry) as lng,
          photos.items::text as photos, tips.items::text as tips
        from public.offline_regions r
        join public.places p on extensions.st_intersects(p.location, r.bbox)
        join public.categories c on c.id = p.category_id
        cross join lateral (
          select round(avg(rating), 1)::float8 as rating, count(*)::int as reviews_count
          from public.reviews where place_id = p.id
        ) reviewed
        cross join lateral (
          select coalesce(jsonb_agg(to_jsonb(ph)), '[]') as items from (
            select storage_path, credit, license_name, license_url, source_url
            from public.place_photos
            where place_id = p.id order by created_at limit 3
          ) ph
        ) photos
        cross join lateral (
          select coalesce(jsonb_agg(to_jsonb(t)), '[]') as items from (
            select body, lang, upvotes from public.place_tips
            where place_id = p.id order by upvotes desc, created_at limit 5
          ) t
        ) tips
        where r.id = $1 and p.status = 'published'
        order by p.id limit $2
        """,
        region_id,
        limit,
    )
