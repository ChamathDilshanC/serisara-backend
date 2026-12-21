"""
Module: test_curated_places.py

Description:
    The places that the migrations publish, and the licence fields of their photos.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import asyncpg
import pytest

LICENCE = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/")
SOURCE = "https://commons.wikimedia.org/wiki/File:Example.jpg"
ADD_PHOTO = (
    "insert into public.place_photos "
    "(place_id, storage_path, credit, license_name, license_url, source_url) "
    "values ($1, 'a.jpg', $2, $3, $4, $5)"
)


async def test_all_places_are_published_and_complete(migrated):
    rows = await migrated.connection.fetch(
        """
        select p.name, p.name_si, p.name_ta, p.description, p.district, p.visit_minutes,
          extensions.st_y(p.location::extensions.geometry) as lat,
          extensions.st_x(p.location::extensions.geometry) as lng
        from public.places p join public.categories c on c.id = p.category_id
        where p.status = 'published'
        """
    )
    assert len({row["name"] for row in rows}) == len(rows) == 32
    for row in rows:
        assert any("\u0d80" <= letter <= "\u0dff" for letter in row["name_si"]), row["name"]
        assert any("\u0b80" <= letter <= "\u0bff" for letter in row["name_ta"]), row["name"]
        assert row["description"], row["name"]
        assert row["district"], row["name"]
        assert row["visit_minutes"], row["name"]
        assert 5.9 < row["lat"] < 9.9, row["name"]
        assert 79.6 < row["lng"] < 81.9, row["name"]


@pytest.mark.parametrize(
    ("lat", "lng", "expected"),
    [
        (7.29, 80.64, {"Temple of the Tooth", "Kandy Lake", "Royal Botanic Gardens, Peradeniya"}),
        (6.87, 81.05, {"Nine Arch Bridge", "Ella Rock", "Little Adam's Peak", "Ravana Falls"}),
        (6.03, 80.22, {"Galle Fort", "Unawatuna Beach"}),
    ],
)
async def test_places_around_a_town(migrated, lat, lng, expected):
    rows = await migrated.connection.fetch(
        "select name from public.nearby_places($1, $2, 10000)", lat, lng
    )
    assert {row["name"] for row in rows} == expected


async def test_our_own_photo_needs_no_licence(sandbox):
    place = await sandbox.add_place()
    await sandbox.connection.execute(ADD_PHOTO, place, None, None, None, None)


async def test_a_photo_with_a_licence_needs_every_field(sandbox):
    place = await sandbox.add_place()
    complete = ("Name", *LICENCE, SOURCE)
    for missing in range(len(complete)):
        values = [None if n == missing else value for n, value in enumerate(complete)]
        await sandbox.rejects(asyncpg.CheckViolationError, ADD_PHOTO, place, *values)
    await sandbox.rejects(
        asyncpg.CheckViolationError, ADD_PHOTO, place, "Name", *LICENCE, "http://example.com/"
    )
    await sandbox.connection.execute(ADD_PHOTO, place, *complete)
