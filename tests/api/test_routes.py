"""
Module: test_routes.py

Description:
    Route endpoints against a mocked Google Routes API.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from app.services import google, usage
from app.services.routing import service
from tests.google import (
    COLOMBO,
    ELLA,
    GALLE,
    KANDY,
    MATRIX_URL,
    ROUTES_URL,
    answer,
    google_route,
    sent,
)

NOW = datetime(2026, 12, 17, 2, 31, tzinfo=UTC)
TRIP = {"origin": COLOMBO, "destination": KANDY}


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    class Clock:
        now = NOW

    monkeypatch.setattr(service, "utc_now", lambda: Clock.now)
    monkeypatch.setattr(google.random, "uniform", lambda *_: 0)
    return Clock


@pytest.fixture(autouse=True)
def billed(monkeypatch):
    events = []

    async def insert(_, user_id, endpoint, batch):
        events.extend(batch)

    monkeypatch.setattr(usage, "insert_usage", insert)
    return events


@pytest.fixture
def routes_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.post(ROUTES_URL)


@pytest.fixture
def matrix_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.post(MATRIX_URL)


@pytest.fixture
def compute(client, auth):
    async def call(**changes):
        return await client.post("/v1/routes/compute", json=TRIP | changes, headers=auth.headers)

    return call


@pytest.fixture
def matrix(client, auth):
    async def call(origins, destinations, **changes):
        body = {"origins": origins, "destinations": destinations, **changes}
        return await client.post("/v1/routes/matrix", json=body, headers=auth.headers)

    return call


async def test_response_is_ranked_and_complete(compute, routes_api):
    advisory = {
        "speedReadingIntervals": [
            # Google omits a start index of 0.
            {"endPolylinePointIndex": 1, "speed": "TRAFFIC_JAM"},
            {"startPolylinePointIndex": 1, "endPolylinePointIndex": 2, "speed": "NORMAL"},
            {"startPolylinePointIndex": 2, "endPolylinePointIndex": 3},
        ]
    }
    routes_api.return_value = answer(
        google_route(110_000, 12_000, 9_000),
        google_route(120_000, 10_000, 8_200, travelAdvisory=advisory),
    )
    response = await compute()
    assert response.status_code == 200
    body = response.json()
    assert [(r["id"], r["label"]) for r in body["routes"]] == [
        ("r0", "fastest"),
        ("r1", "shortcut"),
    ]
    fastest = body["routes"][0]
    assert fastest["traffic_delay_s"] == 1800
    assert fastest["traffic_segments"] == [
        {"start": 0, "end": 1, "speed": "TRAFFIC_JAM"},
        {"start": 1, "end": 2, "speed": "NORMAL"},
    ]
    assert fastest["legs"] == [
        {
            "distance_m": 120_000,
            "duration_s": 10_000,
            "static_duration_s": 8_200,
            "eta": "2026-12-17T10:47:40+05:30",
            "steps": None,
        }
    ]
    assert fastest["stop_order"] == []
    assert body["provider"] == "google"
    assert body["traffic_included"] is True
    assert body["cached"] is False


async def test_default_request_to_google(compute, routes_api, billed):
    routes_api.return_value = answer(google_route())
    await compute()
    assert sent(routes_api) == {
        "origin": {"location": {"latLng": {"latitude": 6.9271, "longitude": 79.8612}}},
        "destination": {"location": {"latLng": {"latitude": 7.2906, "longitude": 80.6337}}},
        "travelMode": "DRIVE",
        "languageCode": "en",
        "regionCode": "lk",
        "units": "METRIC",
        "routingPreference": "TRAFFIC_AWARE",
        "computeAlternativeRoutes": True,
        "extraComputations": ["TRAFFIC_ON_POLYLINE"],
        "routeModifiers": {"avoidTolls": False, "avoidHighways": False, "avoidFerries": False},
    }
    headers = routes_api.calls.last.request.headers
    assert headers["X-Goog-Api-Key"] == "test-google-key"
    mask = headers["X-Goog-FieldMask"].split(",")
    assert "routes.travelAdvisory.speedReadingIntervals" in mask
    assert not any("*" in field or "steps" in field for field in mask)
    assert billed == [("routes.compute_routes.pro", 1)]


async def test_long_trip_uses_the_accurate_traffic_mode(compute, routes_api):
    routes_api.return_value = answer(google_route())
    await compute(destination=ELLA)
    assert sent(routes_api)["routingPreference"] == "TRAFFIC_AWARE_OPTIMAL"


async def test_optimised_order(compute, routes_api):
    routes_api.return_value = answer(
        google_route(legs=3, optimizedIntermediateWaypointIndex=[1, 0])
    )
    response = await compute(destination=ELLA, stops=[KANDY, GALLE], optimize_order=True)
    body = sent(routes_api)
    assert body["optimizeWaypointOrder"] is True
    # Google rejects the optimal mode together with order optimisation.
    assert body["routingPreference"] == "TRAFFIC_AWARE"
    assert "computeAlternativeRoutes" not in body
    mask = routes_api.calls.last.request.headers["X-Goog-FieldMask"]
    assert "routes.optimizedIntermediateWaypointIndex" in mask
    assert response.json()["routes"][0]["stop_order"] == [1, 0]


async def test_order_of_one_stop_is_not_optimised(compute, routes_api):
    routes_api.return_value = answer(google_route(legs=2))
    response = await compute(stops=[GALLE], optimize_order=True)
    assert "optimizeWaypointOrder" not in sent(routes_api)
    assert response.json()["routes"][0]["stop_order"] == [0]


async def test_traffic_is_skipped_for_a_distant_departure(compute, routes_api, billed):
    routes_api.return_value = answer(google_route())
    departure = NOW + timedelta(hours=3, minutes=1)
    response = await compute(departure_time=departure.isoformat())
    body = sent(routes_api)
    assert body["routingPreference"] == "TRAFFIC_UNAWARE"
    assert "departureTime" not in body
    assert "extraComputations" not in body
    assert "travelAdvisory" not in routes_api.calls.last.request.headers["X-Goog-FieldMask"]
    assert response.json()["traffic_included"] is False
    assert billed == [("routes.compute_routes.essentials", 1)]


async def test_near_departure_is_sent_in_utc(compute, routes_api):
    routes_api.return_value = answer(google_route())
    await compute(departure_time="2026-12-17T09:00:00+05:30")
    assert sent(routes_api)["departureTime"] == "2026-12-17T03:30:00Z"


@pytest.mark.parametrize("mode", ["WALK", "BICYCLE"])
async def test_unmotorised_modes_omit_road_options(compute, routes_api, mode):
    routes_api.return_value = answer(google_route())
    await compute(travel_mode=mode)
    assert not {"routingPreference", "routeModifiers", "extraComputations"} & set(sent(routes_api))


async def test_two_wheeler_is_billed_as_enterprise(compute, routes_api, billed):
    routes_api.return_value = answer(google_route())
    await compute(travel_mode="TWO_WHEELER", avoid={"tolls": True})
    assert sent(routes_api)["routeModifiers"]["avoidTolls"] is True
    assert billed == [("routes.compute_routes.enterprise", 1)]


async def test_steps_on_request(compute, routes_api):
    route = google_route()
    route["legs"][0]["steps"] = [
        {
            "distanceMeters": 50,
            "staticDuration": "5s",
            "navigationInstruction": {"maneuver": "TURN_LEFT", "instructions": "Turn left"},
        },
        {"distanceMeters": 1},
    ]
    routes_api.return_value = answer(route)
    response = await compute(include_steps=True, language="si")
    assert sent(routes_api)["languageCode"] == "si"
    assert "routes.legs.steps" in routes_api.calls.last.request.headers["X-Goog-FieldMask"]
    assert response.json()["routes"][0]["legs"][0]["steps"] == [
        {"instruction": "Turn left", "maneuver": "TURN_LEFT", "distance_m": 50, "duration_s": 5}
    ]


async def test_second_request_is_cached_with_a_fresh_arrival_time(
    compute, routes_api, clock, billed, redis
):
    routes_api.return_value = answer(google_route(duration=600))
    first = (await compute()).json()
    clock.now = NOW + timedelta(minutes=2)
    second = (await compute()).json()
    assert routes_api.call_count == len(billed) == 1
    assert second["cached"] is True
    assert second["computed_at"] == first["computed_at"]
    etas = [datetime.fromisoformat(body["routes"][0]["legs"][0]["eta"]) for body in (first, second)]
    assert etas[1] - etas[0] == timedelta(minutes=2)
    assert 300 in redis.expiry.values()


async def test_traffic_cache_is_split_by_five_minutes(compute, routes_api, clock):
    routes_api.return_value = answer(google_route())
    await compute()
    clock.now = NOW + timedelta(minutes=5)
    await compute()
    assert routes_api.call_count == 2


async def test_cache_without_traffic_ignores_the_departure(compute, routes_api, clock, redis):
    routes_api.return_value = answer(google_route())
    await compute(traffic=False)
    clock.now = NOW + timedelta(hours=5)
    assert (await compute(traffic=False)).json()["cached"] is True
    assert 86_400 in redis.expiry.values()


@pytest.mark.parametrize(
    "change",
    [
        {"destination": GALLE},
        {"avoid": {"tolls": True}},
        {"travel_mode": "WALK"},
        {"include_steps": True},
        {"alternatives": False},
    ],
)
async def test_different_requests_do_not_share_a_cache_entry(compute, routes_api, change):
    routes_api.return_value = answer(google_route())
    await compute()
    assert (await compute(**change)).json()["cached"] is False


async def test_no_route_is_404_and_remembered(compute, routes_api):
    routes_api.return_value = answer()
    for _ in range(2):
        response = await compute()
        assert (response.status_code, response.json()["type"]) == (404, "route_not_found")
    assert routes_api.call_count == 1


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(500), httpx.Response(503), httpx.ReadTimeout("x"), httpx.ConnectError("x")],
)
async def test_temporary_failure_is_retried_once(compute, routes_api, failure, billed):
    routes_api.side_effect = [failure, answer(google_route())]
    assert (await compute()).status_code == 200
    assert routes_api.call_count == 2
    assert len(billed) == 1


async def test_lasting_failure_is_502_and_not_cached(compute, routes_api, billed, redis):
    routes_api.return_value = httpx.Response(503)
    response = await compute()
    assert (response.status_code, response.json()["type"]) == (502, "provider_failed")
    assert routes_api.call_count == 2
    assert billed == []
    assert not any(key.startswith("cache:") for key in redis.data)


async def test_slow_provider_is_cut_off(compute, routes_api, monkeypatch):
    attempts = []

    async def hang(_):
        attempts.append(1)
        await google.asyncio.Event().wait()

    monkeypatch.setattr(google, "_ATTEMPT_TIMEOUT_S", 0.02)
    routes_api.side_effect = hang
    assert (await compute()).status_code == 502
    assert len(attempts) == 2


async def test_exhausted_quota_is_503_without_retry(compute, routes_api):
    routes_api.return_value = httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}})
    response = await compute()
    assert (response.status_code, response.json()["type"]) == (503, "quota_exhausted")
    assert routes_api.call_count == 1


async def test_refused_request_is_not_retried_and_reveals_nothing(compute, routes_api):
    routes_api.return_value = httpx.Response(403, json={"error": {"message": "key restricted"}})
    response = await compute()
    assert response.status_code == 502
    assert "key" not in response.text
    assert routes_api.call_count == 1


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"routes": [{"distanceMeters": 1}]}),
        answer(google_route(legs=2)),
    ],
)
async def test_unexpected_answer_is_502(compute, routes_api, reply):
    routes_api.return_value = reply
    assert (await compute()).status_code == 502


@pytest.mark.parametrize(
    ("change", "location"),
    [
        ({"origin": {"lat": 13.08, "lng": 80.27}}, "body.origin.lat"),
        ({"stops": [KANDY] * 11}, "body.stops"),
        ({"stops": [KANDY | {"dwell_minutes": -1}]}, "body.stops.0.dwell_minutes"),
        ({"travel_mode": "FLY"}, "body.travel_mode"),
        ({"departure_time": "2026-12-17T09:00:00"}, "body.departure_time"),
        ({"trafic": False}, "body.trafic"),
    ],
)
async def test_invalid_input(compute, routes_api, change, location):
    response = await compute(**change)
    assert response.status_code == 422
    assert any(item["location"].startswith(location) for item in response.json()["errors"])
    assert not routes_api.called


async def test_past_departure(compute, routes_api):
    routes_api.return_value = answer(google_route())
    old = await compute(departure_time=(NOW - timedelta(minutes=6)).isoformat())
    assert (old.status_code, old.json()["type"]) == (422, "departure_in_past")
    slightly_old = await compute(departure_time=(NOW - timedelta(minutes=4)).isoformat())
    assert slightly_old.status_code == 200
    assert "departureTime" not in sent(routes_api)


async def test_sign_in_is_required(client):
    for path in ("compute", "matrix"):
        assert (await client.post(f"/v1/routes/{path}", json=TRIP)).status_code == 401


async def test_route_limit_applies(compute, routes_api):
    routes_api.return_value = answer(google_route())
    responses = [await compute() for _ in range(31)]
    assert [r.status_code for r in responses] == [200] * 30 + [429]


async def test_matrix(matrix, matrix_api, billed):
    found = {
        "originIndex": 1,
        "status": {},
        "condition": "ROUTE_EXISTS",
        "distanceMeters": 9,
        "duration": "3s",
        "staticDuration": "2s",
    }
    missing = {"status": {}, "condition": "ROUTE_NOT_FOUND"}
    matrix_api.return_value = httpx.Response(200, json=[found, missing])
    response = await matrix([COLOMBO, GALLE], [KANDY])
    keys = ("origin_index", "destination_index", "reachable", "distance_m", "duration_s")
    assert [tuple(item[key] for key in keys) for item in response.json()["elements"]] == [
        (0, 0, False, None, None),
        (1, 0, True, 9, 3),
    ]
    assert "status" in matrix_api.calls.last.request.headers["X-Goog-FieldMask"].split(",")
    assert billed == [("routes.compute_route_matrix.essentials", 2)]
    assert (await matrix([COLOMBO, GALLE], [KANDY])).json()["cached"] is True
    assert (await matrix([GALLE, COLOMBO], [KANDY])).json()["cached"] is False


async def test_matrix_element_error_is_unreachable(matrix, matrix_api):
    matrix_api.return_value = httpx.Response(
        200, json=[{"status": {"code": 3}, "condition": "ROUTE_EXISTS", "distanceMeters": 9}]
    )
    response = await matrix([COLOMBO], [KANDY], traffic=True)
    assert response.json()["elements"][0]["reachable"] is False
    assert response.json()["traffic_included"] is True


async def test_matrix_size_is_capped(matrix, matrix_api):
    response = await matrix([COLOMBO] * 6, [KANDY] * 5)
    assert (response.status_code, response.json()["type"]) == (422, "matrix_too_large")
    assert not matrix_api.called


async def test_matrix_unexpected_answer_is_502(matrix, matrix_api):
    matrix_api.return_value = httpx.Response(200, json={"not": "a list"})
    assert (await matrix([COLOMBO], [KANDY])).status_code == 502
