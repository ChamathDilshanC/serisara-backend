"""
Module: test_row_level_security.py

Description:
    Row level security as seen by the owner, another user, an anonymous caller
    and an admin.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncpg

DENIED = asyncpg.InsufficientPrivilegeError


async def test_private_trip_is_visible_to_its_owner_only(sandbox):
    owner, other = await sandbox.add_user(), await sandbox.add_user()
    trip = await sandbox.add_trip(owner, stops=2)
    for caller, trips, stops in ((owner, 1, 2), (other, 0, 0), (None, 0, 0)):
        await sandbox.become(caller)
        for table, column, expected in (("trips", "id", trips), ("trip_stops", "trip_id", stops)):
            query = f"select count(*) from public.{table} where {column} = $1"  # noqa: S608  # constant
            assert await sandbox.connection.fetchval(query, trip) == expected


async def test_public_trip_is_readable_but_not_writable_by_others(sandbox):
    owner, other = await sandbox.add_user(), await sandbox.add_user()
    trip = await sandbox.add_trip(owner, public=True, stops=1)
    for caller in (None, other):
        await sandbox.become(caller)
        for table, column in (("trips", "id"), ("trip_stops", "trip_id")):
            query = f"select count(*) from public.{table} where {column} = $1"  # noqa: S608  # constant
            assert await sandbox.connection.fetchval(query, trip) == 1
    changed = "update public.trips set title = 'Mine' where id = $1"
    assert await sandbox.connection.execute(changed, trip) == "UPDATE 0"
    assert (
        await sandbox.connection.execute("delete from public.trips where id = $1", trip)
        == "DELETE 0"
    )
    await sandbox.rejects(
        DENIED,
        "insert into public.trip_stops (trip_id, position, label, location) "
        "values ($1, 5, 'x', extensions.st_point(80, 7)::extensions.geography)",
        trip,
    )


async def test_owner_can_change_own_trip_but_not_give_it_away(sandbox):
    owner, other = await sandbox.add_user(), await sandbox.add_user()
    trip = await sandbox.add_trip(owner)
    await sandbox.become(owner)
    changed = "update public.trips set title = 'New' where id = $1"
    assert await sandbox.connection.execute(changed, trip) == "UPDATE 1"
    await sandbox.rejects(DENIED, "update public.trips set user_id = $2 where id = $1", trip, other)
    await sandbox.rejects(
        DENIED, "insert into public.trips (user_id, title) values ($1, 'x')", other
    )


async def test_drafts_are_hidden_and_only_admins_publish(sandbox):
    user = await sandbox.add_user()
    draft = await sandbox.add_place(status="draft")
    count = "select count(*) from public.places where id = $1"
    publish = "update public.places set status = 'published' where id = $1"
    for caller in (None, user):
        await sandbox.become(caller)
        assert await sandbox.connection.fetchval(count, draft) == 0
    assert await sandbox.connection.execute(publish, draft) == "UPDATE 0"
    await sandbox.become(None)
    await sandbox.rejects(DENIED, publish, draft)
    await sandbox.become(user, admin=True)
    assert await sandbox.connection.execute(publish, draft) == "UPDATE 1"
    await sandbox.become(None)
    assert await sandbox.connection.fetchval(count, draft) == 1


async def test_user_metadata_does_not_grant_admin(sandbox):
    user = await sandbox.add_user()
    await sandbox.become(user)
    await sandbox.connection.execute(
        "select set_config('request.jwt.claims', "
        """'{"role":"authenticated","user_metadata":{"role":"admin"}}', true)"""
    )
    assert await sandbox.connection.fetchval("select public.is_admin()") is False


async def test_review_is_public_and_editable_by_its_author_only(sandbox):
    author, other = await sandbox.add_user(), await sandbox.add_user()
    place, draft = await sandbox.add_place(), await sandbox.add_place(status="draft")
    insert = "insert into public.reviews (place_id, user_id, rating) values ($1, $2, 4)"
    await sandbox.become(author)
    await sandbox.connection.execute(insert, place, author)
    await sandbox.rejects(DENIED, insert, place, other)
    await sandbox.rejects(DENIED, insert, draft, author)
    await sandbox.become(other)
    change = "update public.reviews set rating = 1 where place_id = $1"
    assert await sandbox.connection.execute(change, place) == "UPDATE 0"
    await sandbox.become(None)
    count = "select count(*) from public.reviews where place_id = $1"
    assert await sandbox.connection.fetchval(count, place) == 1


async def test_author_cannot_set_upvotes(sandbox):
    author, place = await sandbox.add_user(), await sandbox.add_place()
    await sandbox.become(author)
    await sandbox.connection.execute(
        "insert into public.place_tips (place_id, user_id, body) values ($1, $2, 'Go early')",
        place,
        author,
    )
    await sandbox.rejects(DENIED, "update public.place_tips set upvotes = 999")


async def test_favourites_and_profile_are_private(sandbox):
    owner, other = await sandbox.add_user(), await sandbox.add_user()
    place = await sandbox.add_place()
    await sandbox.become(owner)
    await sandbox.connection.execute(
        "insert into public.favorites (user_id, place_id) values ($1, $2)", owner, place
    )
    await sandbox.become(other)
    assert await sandbox.connection.fetchval("select count(*) from public.favorites") == 0
    assert await sandbox.connection.fetchval("select array_agg(id) from public.profiles") == [other]
    await sandbox.become(None)
    await sandbox.rejects(DENIED, "select * from public.profiles")


async def test_usage_log_is_closed_to_clients(sandbox):
    for caller in (await sandbox.add_user(), None):
        await sandbox.become_backend()
        await sandbox.become(caller)
        await sandbox.rejects(DENIED, "select * from public.api_usage")


async def test_only_admins_can_refresh_a_region(sandbox):
    user = await sandbox.add_user()
    region = await sandbox.connection.fetchval("select id from public.offline_regions limit 1")
    await sandbox.add_place(lat=6.8, lng=81.0)
    refresh = "select public.refresh_offline_region($1)"
    await sandbox.become(user)
    assert await sandbox.connection.fetchval(refresh, region) is None
    await sandbox.become(user, admin=True)
    assert await sandbox.connection.fetchval(refresh, region) == 2
    count = "select places_count from public.offline_regions where id = $1"
    assert await sandbox.connection.fetchval(count, region) == 1
