"""
Module: test_geo_functions.py

Description:
    The nearby and along-route functions against PostGIS.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncpg
import polyline
import pytest

KANDY = (7.2906, 80.6337)


async def _nearby(sandbox, radius=5000, category=None):
    return await sandbox.connection.fetch(
        "select * from public.nearby_places($1, $2, $3, $4)", *KANDY, radius, category
    )


async def test_nearby_returns_published_places_nearest_first(sandbox):
    await sandbox.add_place("far", 7.32, 80.6337)
    await sandbox.add_place("near", 7.295, 80.6337)
    await sandbox.add_place("outside", 7.5, 80.6337)
    await sandbox.add_place("draft", *KANDY, status="draft")
    rows = await _nearby(sandbox)
    assert [row["name"] for row in rows] == ["near", "far"]
    # 0.0044 degrees of latitude is about 487 m.
    assert rows[0]["distance_m"] == pytest.approx(487, abs=3)
    assert (rows[0]["place_lat"], rows[0]["place_lng"]) == (7.295, 80.6337)


async def test_nearby_filters_by_category(sandbox):
    await sandbox.add_place("sand", *KANDY, category="beach")
    await sandbox.add_place("shrine", *KANDY, category="temple")
    assert [row["name"] for row in await _nearby(sandbox, category="temple")] == ["shrine"]
    assert await _nearby(sandbox, category="unknown") == []


async def test_nearby_caps_radius_and_row_count(sandbox):
    await sandbox.add_place("too far", 8.2, 80.6337)  # about 100 km away
    for index in range(55):
        await sandbox.add_place(f"p{index}", *KANDY)
    rows = await _nearby(sandbox, radius=1_000_000)
    assert len(rows) == 50
    assert "too far" not in {row["name"] for row in rows}


async def test_nearby_includes_first_photo(sandbox):
    place = await sandbox.add_place("pictured", *KANDY)
    await sandbox.connection.execute(
        "insert into public.place_photos (place_id, storage_path, created_at) "
        "values ($1, 'b.jpg', now()), ($1, 'a.jpg', now() - interval '1 hour')",
        place,
    )
    assert (await _nearby(sandbox))[0]["photo_path"] == "a.jpg"


async def test_along_route_returns_gems_in_travel_order(sandbox):
    line = polyline.encode([(6.9271, 79.8612), (7.2906, 80.6337)])
    await sandbox.add_place("late", 7.2, 80.44)
    await sandbox.add_place("early", 6.97, 79.95)
    await sandbox.add_place("ordinary", 6.97, 79.95, gem=False)
    await sandbox.add_place("away", 6.0, 80.2)
    rows = await sandbox.connection.fetch("select * from public.places_along_route($1, 5000)", line)
    assert [row["name"] for row in rows] == ["early", "late"]
    assert 0 < rows[0]["route_fraction"] < rows[1]["route_fraction"] < 1
    assert all(row["distance_m"] <= 5000 for row in rows)


async def test_functions_are_stable_and_callable_by_anonymous_users(sandbox):
    volatility = await sandbox.connection.fetch(
        "select provolatile from pg_proc where proname in ('nearby_places', 'places_along_route')"
    )
    assert [row["provolatile"] for row in volatility] == [b"s", b"s"]
    await sandbox.add_place("open", *KANDY)
    await sandbox.become(None)
    assert len(await _nearby(sandbox)) == 1


async def test_nearby_can_use_the_spatial_index(sandbox):
    await sandbox.connection.execute("set local enable_seqscan = off")
    plan = await sandbox.connection.fetch(
        "explain select id from public.places where extensions.st_dwithin("
        "location, extensions.st_point(80.6, 7.3)::extensions.geography, 5000)"
    )
    assert "places_location_idx" in "\n".join(row[0] for row in plan)


async def test_signup_function_cannot_be_called_by_clients(sandbox):
    await sandbox.become(None)
    await sandbox.rejects(
        asyncpg.InsufficientPrivilegeError,
        "select public.refresh_offline_region(gen_random_uuid())",
    )
