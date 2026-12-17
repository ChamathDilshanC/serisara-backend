"""
Module: test_trip_routes.py

Description:
    Computing and saving a trip's route in the real tables.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json
import uuid

import httpx
import pytest
import respx

from tests.google import ROUTES_URL, answer, google_route, sent


@pytest.fixture
def routes_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.post(ROUTES_URL)


async def _saved(sandbox, trip):
    return await sandbox.connection.fetch(
        "select provider, distance_m, legs::text as legs from public.trip_routes "
        "where trip_id = $1",
        trip,
    )


async def _set_options(sandbox, trip, options):
    await sandbox.connection.execute(
        "update public.trips set options = $2::jsonb where id = $1", trip, json.dumps(options)
    )


async def test_route_is_saved_and_replaced(api, sandbox, routes_api, owner):
    trip = await sandbox.add_trip(owner.user_id, stops=3)
    await _set_options(sandbox, trip, {"avoid": {"tolls": True}})
    routes_api.return_value = answer(google_route(distance=500, legs=2))
    response = await api.post(f"/v1/trips/{trip}/route?language=ta", headers=owner.headers)
    assert response.status_code == 200
    request = sent(routes_api)
    assert len(request["intermediates"]) == 1
    assert request["languageCode"] == "ta"
    assert request["routeModifiers"]["avoidTolls"] is True

    rows = await _saved(sandbox, trip)
    assert [(row["provider"], row["distance_m"]) for row in rows] == [("google", 500)]
    assert json.loads(rows[0]["legs"]) == response.json()["routes"][0]["legs"]

    # Another language is another request to Google; the stored row is replaced.
    routes_api.return_value = answer(google_route(distance=600, legs=2))
    await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
    assert [row["distance_m"] for row in await _saved(sandbox, trip)] == [600]


async def test_failure_keeps_the_earlier_route(api, sandbox, routes_api, owner):
    trip = await sandbox.add_trip(owner.user_id, stops=2)
    routes_api.return_value = answer(google_route(distance=500))
    await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
    routes_api.return_value = httpx.Response(429)
    response = await api.post(f"/v1/trips/{trip}/route?language=si", headers=owner.headers)
    assert response.status_code == 503
    assert [row["distance_m"] for row in await _saved(sandbox, trip)] == [500]


async def test_change_during_the_computation_is_a_conflict(api, sandbox, routes_api, owner):
    trip = await sandbox.add_trip(owner.user_id, stops=2)

    async def change_then_answer(_):
        await sandbox.add_stop(trip, 2)
        return answer(google_route())

    routes_api.side_effect = change_then_answer
    response = await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
    assert (response.status_code, response.json()["type"]) == (409, "conflict")
    assert await _saved(sandbox, trip) == []


async def test_unroutable_trips(api, sandbox, routes_api, owner):
    lonely = await sandbox.add_trip(owner.user_id, stops=1)
    strange = await sandbox.add_trip(owner.user_id, stops=2)
    await _set_options(sandbox, strange, {"unknown": 1})
    abroad = await sandbox.add_trip(owner.user_id, stops=2)
    await sandbox.connection.execute(
        "update public.trip_stops set location = extensions.st_point(2.35, 48.85) "
        "where trip_id = $1",
        abroad,
    )
    for trip in (lonely, strange, abroad):
        response = await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
        assert (response.status_code, response.json()["type"]) == (409, "trip_not_routable")
    assert not routes_api.called


async def test_past_departure_is_planned_from_now(api, sandbox, routes_api, owner):
    trip = await sandbox.add_trip(owner.user_id, stops=2)
    await sandbox.connection.execute(
        "update public.trips set depart_at = now() - interval '1 year' where id = $1", trip
    )
    routes_api.return_value = answer(google_route())
    response = await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
    assert response.status_code == 200
    assert "departureTime" not in sent(routes_api)


async def test_only_the_owner_may_compute(api, sandbox, routes_api, owner):
    foreign = await sandbox.add_trip(await sandbox.add_user(), public=True, stops=2)
    refused = await api.post(f"/v1/trips/{foreign}/route", headers=owner.headers)
    assert refused.status_code == 403
    missing = await api.post(f"/v1/trips/{uuid.uuid4()}/route", headers=owner.headers)
    assert missing.status_code == 404
    assert not routes_api.called
