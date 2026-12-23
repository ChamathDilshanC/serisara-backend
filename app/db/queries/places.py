"""
Module: places.py

Description:
    SQL for curated places and reviews. Only published places are ever returned.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-23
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


async def fetch_own_places(
    connection: Connection,
    lat: float,
    lng: float,
    radius_m: int,
    category: str | None,
    language: str,
) -> list[asyncpg.Record]:
    """Return at most 50 places around a point, the nearest first.

    ``name`` is in the requested language, with English filling gaps. ``all_names`` has every
    name and alias, to recognise the same place in another source.
    """
    return await connection.fetch(
        """
        select n.id,
          coalesce(case $5::text when 'si' then p.name_si when 'ta' then p.name_ta end, p.name)
            as name,
          n.description, n.category_slug as category, n.place_lat as lat, n.place_lng as lng,
          n.district, n.google_place_id, n.is_hidden_gem, n.photo_path,
          round(n.distance_m)::int as distance_m, n.visit_minutes, n.rating, n.reviews_count,
          array_remove(array[p.name, p.name_si, p.name_ta] || p.aliases, null) as all_names
        from public.nearby_places($1, $2, $3, $4, 'distance', false) n
        join public.places p on p.id = n.id
        order by n.distance_m, n.id
        """,
        lat,
        lng,
        radius_m,
        category,
        language,
    )


async def search_places(
    connection: Connection,
    term: str,
    near: tuple[float, float] | None,
    language: str,
    limit: int,
) -> list[asyncpg.Record]:
    """Return places with a word in any of their names or aliases that starts with a text.

    Names that begin with the text come first, then the nearest ones. Curated places are few,
    so reading all published ones is cheap and needs no index per language.

    Args:
        connection: An open transaction.
        term: Text in lower case, in NFC form and without zero width joiners.
        near: Latitude and longitude to prefer places around.
        language: Language of the returned names. English fills gaps.
        limit: Largest number of places.
    """
    lat, lng = near or (None, None)
    return await connection.fetch(
        """
        select p.id,
          coalesce(case $4::text when 'si' then p.name_si when 'ta' then p.name_ta end, p.name)
            as name,
          c.slug as category, p.district,
          extensions.st_y(p.location::extensions.geometry) as lat,
          extensions.st_x(p.location::extensions.geometry) as lng
        from public.places p
        join public.categories c on c.id = p.category_id
        cross join lateral (
          -- 1 if a name begins with the text, more if a later word does, null without a match.
          select min(nullif(position(' ' || $1::text in ' ' || written.name), 0)) as start
          from (
            select lower(translate(normalize(n, NFC), chr(8204) || chr(8205), '')) as name
            from unnest(array[p.name, p.name_si, p.name_ta] || p.aliases) as n
          ) written
        ) found
        where p.status = 'published' and found.start is not null
        order by found.start > 1,
          extensions.st_distance(
            p.location, extensions.st_point($3::float8, $2::float8)::extensions.geography
          ) nulls last,
          p.name, p.id
        limit $5
        """,
        term,
        lat,
        lng,
        language,
        limit,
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
            select storage_path, credit, license_name, license_url, source_url
            from public.place_photos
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


async def fetch_photos(connection: Connection, paths: list[str]) -> list[asyncpg.Record]:
    """Return the credit and licence of photos by their storage paths, which are unique."""
    return await connection.fetch(
        """
        select storage_path, credit, license_name, license_url, source_url
        from public.place_photos where storage_path = any($1::text[])
        """,
        paths,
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
