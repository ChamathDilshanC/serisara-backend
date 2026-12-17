"""
Module: test_trips_api.py

Description:
    Trip endpoints against the real tables.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json
import uuid

import pytest

from app.core.redis import RedisUnavailableError
from tests.google import COLOMBO, ELLA, KANDY
from tests.tokens import SignedIn

STOPS = [
    {"label": "Colombo", **COLOMBO},
    {"label": "Kandy", **KANDY, "dwell_minutes": 60, "google_place_id": "ChIJkandy00000"},
    {"label": "Ella", **ELLA},
]
TRIP = {"title": "Hill country", "stops": STOPS}


@pytest.fixture
def call(api, owner):
    async def send(method, path="", *, as_user=owner, key=None, **kwargs):
        headers = as_user.headers | ({"Idempotency-Key": key} if key else {})
        return await api.request(method, f"/v1/trips{path}", headers=headers, **kwargs)

    return send


@pytest.fixture
async def other(sandbox, signer):
    return SignedIn(signer, await sandbox.add_user())


async def _count(sandbox, owner):
    return await sandbox.connection.fetchval(
        "select count(*) from public.trips where user_id = $1", owner.user_id
    )


async def _add_route(sandbox, trip_id, legs="[]"):
    await sandbox.connection.execute(
        "insert into public.trip_routes (trip_id, provider, polyline, distance_m, duration_s, "
        "static_duration_s, legs) values ($1, 'google', 'p', 1, 2, 3, $2::jsonb)",
        uuid.UUID(str(trip_id)),
        legs,
    )


async def test_create_and_read(call, sandbox):
    place = await sandbox.add_place()
    stops = [STOPS[0] | {"place_id": str(place)}, *STOPS[1:]]
    body = {
        "title": "  Hill country ",
        "travel_mode": "TWO_WHEELER",
        "depart_at": "2027-01-05T08:00:00+05:30",
        "options": {"avoid": {"tolls": True}},
        "stops": stops,
    }
    created = await call("POST", json=body)
    assert created.status_code == 201
    trip = created.json()
    assert created.headers["Location"] == f"/v1/trips/{trip['id']}"
    assert trip["title"] == "Hill country"
    assert trip["depart_at"] == "2027-01-05T02:30:00Z"
    assert trip["options"]["avoid"] == {"tolls": True, "highways": False, "ferries": False}
    assert trip["is_public"] is False
    assert trip["stop_count"] == 3
    assert trip["route"] is None
    assert [stop["position"] for stop in trip["stops"]] == [0, 1, 2]
    second = {key: value for key, value in trip["stops"][1].items() if key != "id"}
    assert second == STOPS[1] | {"position": 1, "place_id": None}
    assert trip["stops"][0]["place_id"] == str(place)
    assert (await call("GET", f"/{trip['id']}")).json() == trip


async def test_trip_without_stops(call):
    created = await call("POST", json={"title": "Later"})
    assert created.status_code == 201
    assert created.json()["stops"] == []


async def test_failed_stop_leaves_no_trip(call, sandbox, owner):
    stops = [STOPS[0] | {"place_id": str(uuid.uuid4())}]
    response = await call("POST", json={"title": "T", "stops": stops})
    assert (response.status_code, response.json()["type"]) == (422, "unknown_place")
    assert await _count(sandbox, owner) == 0


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": "   "},
        {"title": "x" * 121},
        {"title": "a\x00b"},
        {"title": "T", "stops": STOPS * 4},
        {"title": "T", "stops": [{"label": "London", "lat": 51.5, "lng": -0.1}]},
        {"title": "T", "stops": [{**COLOMBO, "label": ""}]},
        {"title": "T", "depart_at": "2027-01-05T08:00:00"},
        {"title": "T", "depart_at": "0001-01-01T00:00:00+05:30"},
        {"title": "T", "options": {"unknown": 1}},
        {"title": "T", "user_id": str(uuid.uuid4())},
    ],
)
async def test_invalid_trip(call, body):
    assert (await call("POST", json=body)).status_code == 422


async def test_retry_returns_the_same_trip(call, sandbox, owner, other):
    first = await call("POST", json=TRIP, key="key-12345")
    again = await call("POST", json=TRIP, key="key-12345")
    assert "Idempotency-Replayed" not in first.headers
    assert again.status_code == 201
    assert again.headers["Idempotency-Replayed"] == "true"
    assert again.json() == first.json()
    assert await _count(sandbox, owner) == 1

    foreign = await call("POST", as_user=other, json=TRIP, key="key-12345")
    assert foreign.json()["id"] != first.json()["id"]
    assert (await call("POST", json=TRIP)).json()["id"] != first.json()["id"]


async def test_key_cannot_be_reused_for_another_trip(call):
    await call("POST", json=TRIP, key="key-12345")
    response = await call("POST", json=TRIP | {"title": "Other"}, key="key-12345")
    assert (response.status_code, response.json()["type"]) == (422, "idempotency_key_reused")


async def test_retry_is_safe_while_redis_is_down(call, sandbox, owner, redis):
    first = await call("POST", json=TRIP, key="key-12345")
    redis.error = RedisUnavailableError()
    redis.data.clear()
    again = await call("POST", json=TRIP, key="key-12345")
    assert again.json()["id"] == first.json()["id"]
    assert await _count(sandbox, owner) == 1


async def test_late_retry_does_not_restore_a_deleted_trip(call, sandbox, owner):
    trip = (await call("POST", json=TRIP, key="key-12345")).json()
    await call("DELETE", f"/{trip['id']}")
    assert (await call("POST", json=TRIP, key="key-12345")).status_code == 409
    assert await _count(sandbox, owner) == 0


async def test_failed_request_does_not_use_up_its_key(call):
    stops = [STOPS[0] | {"place_id": str(uuid.uuid4())}]
    assert (await call("POST", json=TRIP | {"stops": stops}, key="key-12345")).status_code == 422
    assert (await call("POST", json=TRIP, key="key-12345")).status_code == 201


async def test_invalid_key(call):
    assert (await call("POST", json=TRIP, key="short")).status_code == 422


async def test_pages_cover_every_trip_once(call, sandbox, owner, other):
    expected = []
    for minute in (3, 2, 2, 2, 1):
        trip = await sandbox.add_trip(owner.user_id)
        expected.append((minute, trip))
        # The trigger would overwrite the time, so it is switched off for this statement.
        await sandbox.connection.execute("set local session_replication_role = replica")
        await sandbox.connection.execute(
            "update public.trips set updated_at = timestamptz '2026-12-17 08:00Z' "
            "+ make_interval(mins => $2) where id = $1",
            trip,
            minute,
        )
        await sandbox.connection.execute("set local session_replication_role = origin")
    await sandbox.add_trip(other.user_id, public=True)
    expected.sort(reverse=True)

    seen, cursor, sizes = [], None, []
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (await call("GET", params=params)).json()
        seen += [uuid.UUID(trip["id"]) for trip in page["trips"]]
        sizes.append(len(page["trips"]))
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == [trip for _, trip in expected]
    assert sizes == [2, 2, 1]


async def test_full_last_page_has_no_cursor(call, sandbox, owner):
    for _ in range(2):
        await sandbox.add_trip(owner.user_id, stops=2)
    page = (await call("GET", params={"limit": 2})).json()
    assert page["next_cursor"] is None
    assert [trip["stop_count"] for trip in page["trips"]] == [2, 2]


@pytest.mark.parametrize("cursor", ["x", "é", "e30=", "WyIyMDI2IiwgMV0="])
async def test_invalid_cursor(call, cursor):
    response = await call("GET", params={"cursor": cursor})
    assert (response.status_code, response.json()["type"]) == (400, "invalid_cursor")


async def test_page_size_is_bounded(call):
    for limit in (0, 51):
        assert (await call("GET", params={"limit": limit})).status_code == 422


async def test_update_changes_only_given_fields(call):
    trip = (await call("POST", json=TRIP | {"depart_at": "2027-01-05T08:00:00Z"})).json()
    path = f"/{trip['id']}"
    renamed = (await call("PATCH", path, json={"title": "New", "is_public": True})).json()
    assert (renamed["title"], renamed["is_public"]) == ("New", True)
    assert renamed["depart_at"] == trip["depart_at"]
    assert renamed["stops"] == trip["stops"]
    assert (await call("PATCH", path, json={"depart_at": None})).json()["depart_at"] is None


@pytest.mark.parametrize("body", [{}, {"title": None}, {"travel_mode": None}, {"stops": []}])
async def test_invalid_update(call, body):
    trip = (await call("POST", json=TRIP)).json()
    assert (await call("PATCH", f"/{trip['id']}", json=body)).status_code == 422


@pytest.mark.parametrize(
    ("change", "keeps_route"),
    [
        ({"title": "New"}, True),
        ({"is_public": True}, True),
        ({"travel_mode": "WALK"}, False),
        ({"depart_at": "2027-01-05T08:00:00Z"}, False),
        ({"options": {"avoid": {"ferries": True}}}, False),
    ],
)
async def test_route_is_dropped_when_it_no_longer_fits(call, sandbox, change, keeps_route):
    trip = (await call("POST", json=TRIP)).json()
    await _add_route(sandbox, trip["id"])
    updated = await call("PATCH", f"/{trip['id']}", json=change)
    assert (updated.json()["route"] is not None) is keeps_route


async def test_replace_stops(call, sandbox):
    trip = (await call("POST", json=TRIP)).json()
    await _add_route(sandbox, trip["id"])
    path = f"/{trip['id']}/stops"
    replaced = (await call("PUT", path, json={"stops": STOPS[::-1]})).json()
    assert [stop["label"] for stop in replaced["stops"]] == ["Ella", "Kandy", "Colombo"]
    assert replaced["route"] is None
    assert (await call("PUT", path, json={"stops": []})).json()["stop_count"] == 0
    assert (await call("PUT", path, json={})).status_code == 422


async def test_failed_replacement_keeps_the_stops(call):
    trip = (await call("POST", json=TRIP)).json()
    broken = [STOPS[0] | {"place_id": str(uuid.uuid4())}]
    assert (await call("PUT", f"/{trip['id']}/stops", json={"stops": broken})).status_code == 422
    assert (await call("GET", f"/{trip['id']}")).json()["stops"] == trip["stops"]


async def test_delete(call):
    trip = (await call("POST", json=TRIP)).json()
    deleted = await call("DELETE", f"/{trip['id']}")
    assert (deleted.status_code, deleted.content) == (204, b"")
    assert (await call("GET", f"/{trip['id']}")).status_code == 404
    assert (await call("DELETE", f"/{trip['id']}")).status_code == 404


async def test_other_users_are_refused(call, other):
    trip = (await call("POST", json=TRIP | {"is_public": True})).json()
    path = f"/{trip['id']}"
    attempts = [
        ("GET", path, None),
        ("PATCH", path, {"title": "Mine"}),
        ("PUT", f"{path}/stops", {"stops": []}),
        ("DELETE", path, None),
    ]
    for method, target, body in attempts:
        assert (await call(method, target, as_user=other, json=body)).status_code == 403
    assert (await call("GET", path)).json() == trip


async def test_deleted_account(call, signer):
    response = await call("POST", as_user=SignedIn(signer), json=TRIP)
    assert response.status_code == 401


async def test_unexpected_json_from_direct_writes_is_tolerated(call, sandbox):
    trip = (await call("POST", json=TRIP)).json()
    await _add_route(sandbox, trip["id"], legs=json.dumps([{"strange": 1}]))
    await sandbox.connection.execute(
        "update public.trips set options = '{\"strange\": 1}' where id = $1", uuid.UUID(trip["id"])
    )
    response = await call("GET", f"/{trip['id']}")
    assert response.status_code == 200
    assert response.json()["route"] is None
    assert response.json()["options"]["avoid"]["tolls"] is False


async def test_sign_in_is_required(api):
    for method, path in (("GET", ""), ("POST", ""), ("GET", f"/{uuid.uuid4()}")):
        assert (await api.request(method, f"/v1/trips{path}", json={})).status_code == 401
