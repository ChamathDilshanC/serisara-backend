"""
Module: test_trip_routes.py

Description:
    Computing the route of a trip in the real tables.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from tests.geoapify import COLOMBO, ROUTING_URL, answer, geoapify_route, sent


@pytest.fixture
def routes_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(ROUTING_URL)


async def _set_options(sandbox, trip, options):
    await sandbox.connection.execute(
        "update public.trips set options = $2::jsonb where id = $1", trip, json.dumps(options)
    )


async def test_route_follows_the_saved_trip(api, sandbox, routes_api, owner):
    trip = await sandbox.add_trip(owner.user_id, stops=3)
    await _set_options(sandbox, trip, {"avoid": {"tolls": True}})
    routes_api.return_value = answer(geoapify_route(distance=500, legs=2))
    response = await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
    assert response.status_code == 200
    route = response.json()["routes"][0]
    assert route["distance_m"] == 500
    assert route["legs"][0]["steps"]
    request = sent(routes_api)
    assert request["waypoints"] == "6.9,80.5|6.9,80.5|6.9,80.5"
    assert request["avoid"] == "tolls"
    # The saved order is never changed.
    assert "optimize_stops" not in request


async def test_provider_failure(api, sandbox, routes_api, owner):
    trip = await sandbox.add_trip(owner.user_id, stops=2)
    routes_api.return_value = httpx.Response(429)
    response = await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
    assert (response.status_code, response.json()["type"]) == (503, "quota_exhausted")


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


async def test_a_stop_whose_position_has_expired(api, sandbox, routes_api, owner):
    stops = [{"label": "Home", **COLOMBO}, {"google_place_id": "ChIJnoposition"}]
    saved = await api.post("/v1/trips", json={"title": "T", "stops": stops}, headers=owner.headers)
    url = f"/v1/trips/{saved.json()['id']}/route"
    response = await api.post(url, headers=owner.headers)
    assert (response.status_code, response.json()["type"]) == (409, "trip_not_routable")
    assert not routes_api.called


async def test_past_departure_is_planned_from_now(api, sandbox, routes_api, owner):
    trip = await sandbox.add_trip(owner.user_id, stops=2)
    await sandbox.connection.execute(
        "update public.trips set depart_at = now() - interval '1 year' where id = $1", trip
    )
    routes_api.return_value = answer(geoapify_route())
    response = await api.post(f"/v1/trips/{trip}/route", headers=owner.headers)
    departure = datetime.fromisoformat(response.json()["departure_time"])
    assert abs(datetime.now(UTC) - departure) < timedelta(minutes=5)


async def test_only_the_owner_may_compute(api, sandbox, routes_api, owner):
    foreign = await sandbox.add_trip(await sandbox.add_user(), public=True, stops=2)
    refused = await api.post(f"/v1/trips/{foreign}/route", headers=owner.headers)
    assert refused.status_code == 403
    missing = await api.post(f"/v1/trips/{uuid.uuid4()}/route", headers=owner.headers)
    assert missing.status_code == 404
    assert not routes_api.called
