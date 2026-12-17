"""
Module: test_google_terms.py

Description:
    Proves the storage rules of ADR 0002 against the real tables: no Google content in
    Redis or Postgres, and positions from Google for less than 30 days.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json
import uuid

import asyncpg
import httpx
import pytest
import respx

from tests.google import (
    AUTOCOMPLETE_URL,
    COLOMBO,
    KANDY,
    MATRIX_URL,
    PLACE,
    PLACE_ID,
    PLACE_URL,
    ROUTES_URL,
    SUGGESTIONS,
    answer,
    google_route,
    rejected,
    sent,
)

POSITION = {"lat": PLACE["location"]["latitude"], "lng": PLACE["location"]["longitude"]}
# Values that appear nowhere else, so finding one proves that Google content was stored.
DISTANCE, DURATION, STATIC = 987_654, 76_543, 65_432
NAME, ADDRESS = "Google name marker", "Google address marker"


@pytest.fixture
def google():
    """Answer every Google endpoint with recognisable content."""
    element = {
        "originIndex": 0,
        "destinationIndex": 0,
        "status": {},
        "condition": "ROUTE_EXISTS",
        "distanceMeters": DISTANCE,
        "duration": f"{DURATION}s",
        "staticDuration": f"{STATIC}s",
    }
    with respx.mock(assert_all_called=False) as mock:
        mock.post(ROUTES_URL).mock(return_value=answer(google_route(DISTANCE, DURATION, STATIC)))
        mock.post(MATRIX_URL).respond(json=[element])
        mock.post(AUTOCOMPLETE_URL).respond(text=json.dumps(SUGGESTIONS).replace("Ella Rock", NAME))
        mock.get(PLACE_URL).respond(
            json=PLACE | {"displayName": {"text": NAME}, "formattedAddress": ADDRESS}
        )
        yield mock


async def _everything_in_postgres(sandbox) -> str:
    """Return all rows of all tables in the public schema as text."""
    tables = await sandbox.connection.fetch(
        "select tablename from pg_tables where schemaname = 'public'"
    )
    content = []
    for table in tables:
        name = table["tablename"]
        rows = await sandbox.connection.fetch(
            f'select to_jsonb(t)::text as row from public."{name}" t'  # noqa: S608  # catalogue
        )
        content += [row["row"] for row in rows]
    return "\n".join(content)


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


async def test_no_google_content_reaches_redis_or_postgres(api, sandbox, owner, google, redis):
    trip = await _save_trip(
        api, owner, {"label": "Home", **COLOMBO}, {"google_place_id": PLACE_ID, **POSITION}
    )
    body = {"origin": COLOMBO, "destination": KANDY}
    matrix = {"origins": [COLOMBO], "destinations": [KANDY]}
    responses = [
        await api.post("/v1/routes/compute", json=body, headers=owner.headers),
        await api.post("/v1/routes/matrix", json=matrix, headers=owner.headers),
        await api.get("/v1/places/autocomplete?q=ella", headers=owner.headers),
        await api.get(f"/v1/places/{PLACE_ID}", headers=owner.headers),
        await api.post(f"/v1/trips/{trip['id']}/route", headers=owner.headers),
    ]
    for response in responses:
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
    # The markers really were in the answers.
    assert str(DISTANCE) in responses[0].text
    assert NAME in responses[2].text
    assert ADDRESS in responses[3].text

    stored = await _everything_in_postgres(sandbox)
    assert PLACE_ID in stored  # place IDs are allowed, and the scan sees the stop
    line = google_route()["polyline"]["encodedPolyline"]
    markers = [line, str(DISTANCE), str(DURATION), str(STATIC)]
    markers += [NAME, ADDRESS, "maps.google.com", "tourist_attraction"]
    in_redis = json.dumps(redis.data)
    for marker in markers:
        assert marker not in stored
        assert marker not in in_redis
    # Only rate limit counters are left: their values are numbers.
    assert all(isinstance(value, int) for value in redis.data.values())


async def test_every_request_is_computed_again(api, sandbox, owner, google):
    trip = await _save_trip(api, owner, {"label": "A", **COLOMBO}, {"label": "B", **KANDY})
    for _ in range(2):
        response = await api.post(f"/v1/trips/{trip['id']}/route", headers=owner.headers)
        assert response.json()["cached"] is False
    assert google.post(ROUTES_URL).call_count == 2
    again = await api.get(f"/v1/trips/{trip['id']}", headers=owner.headers)
    assert again.json()["route"] is None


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


async def test_cleared_position_is_fetched_again_once(api, sandbox, owner, google):
    # Two stops at the same place need one request.
    trip = await _save_trip(
        api,
        owner,
        {"label": "Home", **COLOMBO},
        {"google_place_id": PLACE_ID},
        {"google_place_id": PLACE_ID},
    )
    google.post(ROUTES_URL).mock(return_value=answer(google_route(legs=2)))
    url = f"/v1/trips/{trip['id']}/route"
    for _ in range(2):
        assert (await api.post(url, headers=owner.headers)).status_code == 200
    details = google.get(PLACE_URL)
    assert details.call_count == 1
    # Only the position is requested, which is cheaper than full details.
    assert details.calls.last.request.headers["X-Goog-FieldMask"] == "location"
    destination = sent(google.post(ROUTES_URL))["destination"]["location"]["latLng"]
    assert destination == PLACE["location"]
    skus = await sandbox.connection.fetch(
        "select provider_sku from public.api_usage where user_id = $1", owner.user_id
    )
    assert [row["provider_sku"] for row in skus].count("places.details.essentials") == 1
    fresh = await sandbox.connection.fetchval(
        "select count(*) from public.trip_stops where coords_fetched_at = now()"
    )
    assert fresh == 2


@pytest.mark.parametrize(
    ("reply", "status", "code"),
    [
        (rejected(404, "NOT_FOUND"), 409, "trip_not_routable"),
        (httpx.Response(429), 503, "quota_exhausted"),
    ],
)
async def test_failed_lookup_of_a_position(api, sandbox, owner, google, reply, status, code):
    trip = await _save_trip(api, owner, {"label": "A", **COLOMBO}, {"google_place_id": PLACE_ID})
    google.get(PLACE_URL).mock(return_value=reply)
    response = await api.post(f"/v1/trips/{trip['id']}/route", headers=owner.headers)
    assert (response.status_code, response.json()["type"]) == (status, code)
    assert not google.post(ROUTES_URL).called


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


async def test_offline_pack_has_only_own_content(api, sandbox, owner, google):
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
    assert not google.calls
