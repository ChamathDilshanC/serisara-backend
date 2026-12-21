"""
Module: test_schema.py

Description:
    Constraints, triggers, seed data and safety properties of the schema.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncpg
import pytest

NOW_ISH = "now() - interval '1 day'"


async def test_sign_up_creates_profile(sandbox):
    user = await sandbox.add_user(full_name="  Nimal  ")
    row = await sandbox.connection.fetchrow("select * from public.profiles where id = $1", user)
    assert (row["display_name"], row["locale"]) == ("Nimal", "en")


@pytest.mark.parametrize("metadata", [{}, {"name": "x" * 500}, {"avatar_url": "u" * 5000}])
async def test_sign_up_never_fails_on_odd_metadata(sandbox, metadata):
    user = await sandbox.add_user(**metadata)
    assert await sandbox.connection.fetchval("select 1 from public.profiles where id = $1", user)


@pytest.mark.parametrize("rating", [0, 6])
async def test_rating_must_be_one_to_five(sandbox, rating):
    user, place = await sandbox.add_user(), await sandbox.add_place()
    await sandbox.rejects(
        asyncpg.CheckViolationError,
        "insert into public.reviews (place_id, user_id, rating) values ($1, $2, $3)",
        place,
        user,
        rating,
    )


async def test_one_review_per_user_and_place(sandbox):
    user, place = await sandbox.add_user(), await sandbox.add_place()
    insert = "insert into public.reviews (place_id, user_id, rating) values ($1, $2, 5)"
    await sandbox.connection.execute(insert, place, user)
    await sandbox.rejects(asyncpg.UniqueViolationError, insert, place, user)


async def test_trip_holds_at_most_ten_stops(sandbox):
    trip = await sandbox.add_trip(await sandbox.add_user(), stops=10)
    for position, error in (
        (10, asyncpg.CheckViolationError),
        (-1, asyncpg.CheckViolationError),
        (9, asyncpg.UniqueViolationError),
    ):
        with pytest.raises(error):
            async with sandbox.connection.transaction():
                await sandbox.add_stop(trip, position)


async def test_stops_can_swap_positions_in_one_transaction(sandbox):
    trip = await sandbox.add_trip(await sandbox.add_user(), stops=2)
    await sandbox.connection.execute("set constraints public.trip_stops_position_unique deferred")
    await sandbox.connection.execute(
        "update public.trip_stops set position = 1 - position where trip_id = $1", trip
    )
    await sandbox.connection.execute("set constraints all immediate")


async def test_update_stamps_updated_at(sandbox):
    trip = await sandbox.add_trip(await sandbox.add_user())
    await sandbox.connection.execute(
        f"update public.trips set title = 'New', updated_at = {NOW_ISH} where id = $1",  # noqa: S608  # constant
        trip,
    )
    fresh = "select updated_at = now() from public.trips where id = $1"
    assert await sandbox.connection.fetchval(fresh, trip)


async def test_deleting_a_user_removes_content_but_keeps_usage(sandbox):
    user = await sandbox.add_user()
    trip = await sandbox.add_trip(user, stops=1)
    await sandbox.connection.execute(
        "insert into public.api_usage (user_id, endpoint, provider_sku) values ($1, 'e', 's')", user
    )
    await sandbox.connection.execute("delete from auth.users where id = $1", user)
    count = "select count(*) from public.trip_stops where trip_id = $1"
    assert await sandbox.connection.fetchval(count, trip) == 0
    assert await sandbox.connection.fetchval(
        "select count(*) from public.api_usage where user_id is null and endpoint = 'e'"
    )


async def test_every_table_has_row_level_security(sandbox):
    unprotected = await sandbox.connection.fetch(
        "select relname from pg_class where relnamespace = 'public'::regnamespace "
        "and relkind = 'r' and not relrowsecurity"
    )
    assert unprotected == []


async def test_every_function_pins_its_search_path(sandbox):
    loose = await sandbox.connection.fetch(
        "select proname from pg_proc where pronamespace = 'public'::regnamespace "
        "and not coalesce(proconfig::text like '%search_path%', false)"
    )
    assert loose == []


async def test_every_foreign_key_has_an_index(sandbox):
    missing = await sandbox.connection.fetch(
        """
        select c.conrelid::regclass::text as table_name, c.conname
        from pg_constraint c
        where c.contype = 'f' and c.connamespace = 'public'::regnamespace
          and not exists (
            select 1 from pg_index i
            where i.indrelid = c.conrelid and i.indkey[0] = c.conkey[1]
          )
        """
    )
    assert missing == []


async def test_seed_has_translated_categories_and_only_draft_samples(sandbox):
    slugs = await sandbox.connection.fetch(
        "select slug from public.categories "
        "where name_si ~ '[\u0d80-\u0dff]' and name_ta ~ '[\u0b80-\u0bff]'"
    )
    assert {row["slug"] for row in slugs} == {
        "beach",
        "waterfall",
        "temple",
        "hike",
        "food",
        "viewpoint",
        "attraction",
        "nature",
        "heritage",
    }
    samples = await sandbox.connection.fetch(
        "select distinct status from public.places where name like '[SAMPLE]%'"
    )
    assert [row["status"] for row in samples] == ["draft"]
