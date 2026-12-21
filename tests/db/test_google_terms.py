"""
Module: test_google_terms.py

Description:
    Proves against the real tables that positions which came from Google are kept for less
    than 30 days. New ones no longer arrive, but stops saved earlier can still have one.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import uuid

import asyncpg

from tests.geoapify import COLOMBO

PLACE_ID = "ChIJA3B6D9FT4joRjYPTMk0uCzI"
POSITION = {"lat": 6.857, "lng": 81.047}


async def _save_trip(api, owner, *stops):
    response = await api.post(
        "/v1/trips", json={"title": "T", "stops": list(stops)}, headers=owner.headers
    )
    assert response.status_code == 201
    return response.json()


async def _age(sandbox, days):
    await sandbox.connection.execute(
        "update public.trip_stops set coords_fetched_at = now() - make_interval(days => $1) "
        "where coords_source = 'google'",
        days,
    )


async def _purge(sandbox):
    return await sandbox.connection.fetchval("select public.purge_google_coordinates()")


async def test_the_source_of_a_position_is_derived(api, sandbox, owner):
    place = await sandbox.add_place("Falls", lat=6.9, lng=80.5)
    trip = await _save_trip(
        api,
        owner,
        {"label": "Home", **COLOMBO},
        {"google_place_id": PLACE_ID, **POSITION},
        # The position of a curated place is ours, whatever the client sends.
        {"place_id": str(place), "google_place_id": PLACE_ID, **POSITION},
        {"google_place_id": "ChIJnoposition"},
    )
    keys = ("coords_source", "lat", "lng", "label", "place_name")
    assert [tuple(stop[key] for key in keys) for stop in trip["stops"]] == [
        ("user", COLOMBO["lat"], COLOMBO["lng"], "Home", None),
        ("google", POSITION["lat"], POSITION["lng"], None, None),
        ("serisara", 6.9, 80.5, None, "Falls"),
        ("google", None, None, None, None),
    ]
    dates = await sandbox.connection.fetch(
        "select coords_fetched_at is not null as dated from public.trip_stops "
        "where trip_id = $1 order by position",
        uuid.UUID(trip["id"]),
    )
    assert [row["dated"] for row in dates] == [False, True, False, False]


async def test_cleanup_removes_only_old_google_positions(api, sandbox, owner):
    trip = await _save_trip(
        api, owner, {"label": "Home", **COLOMBO}, {"google_place_id": PLACE_ID, **POSITION}
    )
    await _age(sandbox, 28)
    assert await _purge(sandbox) == 0
    await _age(sandbox, 31)
    assert await _purge(sandbox) == 1
    stops = (await api.get(f"/v1/trips/{trip['id']}", headers=owner.headers)).json()["stops"]
    assert [stop["lat"] for stop in stops] == [COLOMBO["lat"], None]
    assert stops[1]["google_place_id"] == PLACE_ID


async def test_no_position_can_pass_thirty_days_between_two_daily_runs(api, sandbox, owner):
    await _save_trip(api, owner, {"google_place_id": PLACE_ID, **POSITION})
    await sandbox.connection.execute(
        "update public.trip_stops set coords_fetched_at = now() - interval '29 days 1 second' "
        "where coords_source = 'google'"
    )
    assert await _purge(sandbox) == 1


async def test_cleanup_is_scheduled_daily_and_closed_to_clients(sandbox, owner):
    job = await sandbox.connection.fetchrow(
        "select schedule, command, active from cron.job where jobname = 'purge-google-coordinates'"
    )
    minute, hour, *rest = job["schedule"].split()
    assert (minute.isdigit(), hour.isdigit(), rest) == (True, True, ["*", "*", "*"])
    assert "purge_google_coordinates" in job["command"]
    assert job["active"]
    for caller in (None, owner.user_id):
        await sandbox.become(caller)
        await sandbox.rejects(
            asyncpg.InsufficientPrivilegeError, "select public.purge_google_coordinates()"
        )


async def test_saving_stops_again_does_not_extend_the_thirty_days(api, sandbox, owner):
    trip = await _save_trip(api, owner, {"google_place_id": PLACE_ID, **POSITION})
    url = f"/v1/trips/{trip['id']}/stops"

    async def age_after(stop):
        await _age(sandbox, 20)
        saved = await api.put(url, json={"stops": [stop]}, headers=owner.headers)
        assert saved.status_code == 200
        assert saved.json()["stops"][0]["lat"] == stop.get("lat", POSITION["lat"])
        return await sandbox.connection.fetchval(
            "select extract(day from now() - coords_fetched_at)::int from public.trip_stops "
            "where trip_id = $1",
            uuid.UUID(trip["id"]),
        )

    assert await age_after({"google_place_id": PLACE_ID, **POSITION}) == 20
    assert await age_after({"google_place_id": PLACE_ID}) == 20
    # Another position can only come from a new request to Google.
    assert await age_after({"google_place_id": PLACE_ID, "lat": 6.8, "lng": 81.0}) == 0


async def test_constraints_stop_mislabelled_positions(sandbox):
    trip = await sandbox.add_trip(await sandbox.add_user())
    insert = (
        "insert into public.trip_stops (trip_id, position, location, google_place_id, "
        "coords_source, coords_fetched_at) values ($1, 0, $2::text::extensions.geography, $3, "
        "$4, $5::text::timestamptz)"
    )
    point, day = "POINT(80.5 6.9)", "2026-12-17"
    for values in (
        (point, None, "google", day),  # nothing to look the position up with
        (point, PLACE_ID, "google", None),  # no date, so it would never be cleared
        (point, PLACE_ID, "user", None),  # Google content declared as the user's
        (None, None, "user", None),  # no position at all
        (point, None, "user", day),
    ):
        await sandbox.rejects(asyncpg.CheckViolationError, insert, trip, *values)


async def test_offline_pack_has_only_own_content(api, sandbox, owner):
    region, place = await sandbox.add_region(), await sandbox.add_place()
    await sandbox.connection.execute(
        "update public.places set google_place_id = $2 where id = $1", place, PLACE_ID
    )
    response = await api.get(f"/v1/offline/regions/{region}/bundle", headers=owner.headers)
    assert set(response.json()["places"][0]) == {
        "id",
        "name",
        "description",
        "category",
        "lat",
        "lng",
        "district",
        "google_place_id",
        "is_hidden_gem",
        "visit_minutes",
        "rating",
        "reviews_count",
        "photos",
        "tips",
    }
