"""
Module: test_routes.py

Description:
    The route endpoint against a mocked Geoapify Routing API.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from app.services import geoapify, usage
from app.services.routing import service
from tests.geoapify import (
    COLOMBO,
    ELLA,
    GALLE,
    KANDY,
    LINE,
    ROUTING_URL,
    answer,
    geoapify_route,
    refused,
    sent,
    travel_order,
)

NOW = datetime(2026, 12, 17, 2, 31, tzinfo=UTC)
TRIP = {"origin": COLOMBO, "destination": KANDY}
SKU = "geoapify.routing"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    class Clock:
        now = NOW

    monkeypatch.setattr(service, "utc_now", lambda: Clock.now)
    monkeypatch.setattr(geoapify.random, "uniform", lambda *_: 0)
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
        yield mock.get(ROUTING_URL)


@pytest.fixture
def compute(client, auth):
    async def call(**changes):
        return await client.post("/v1/routes/compute", json=TRIP | changes, headers=auth.headers)

    return call


async def test_response_is_complete(compute, routes_api):
    routes_api.return_value = answer(geoapify_route(120_000.4, 9999.7))
    response = await compute()
    assert response.status_code == 200
    assert response.json() == {
        "routes": [
            {
                "distance_m": 120_000,
                "duration_s": 10_000,
                "polyline": LINE,
                "legs": [
                    {
                        "distance_m": 120_000,
                        "duration_s": 10_000,
                        "eta": "2026-12-17T10:47:40+05:30",
                        "steps": None,
                    }
                ],
                "stop_order": [],
            }
        ],
        "provider": "geoapify",
        "departure_time": "2026-12-17T02:31:00Z",
        "cached": False,
        "computed_at": "2026-12-17T02:31:00Z",
    }


async def test_default_request_to_geoapify(compute, routes_api, billed):
    routes_api.return_value = answer(geoapify_route())
    await compute()
    assert sent(routes_api) == {
        "waypoints": "6.9271,79.8612|7.2906,80.6337",
        "mode": "drive",
        "traffic": "approximated",
        "details": "polyline5",
        "units": "metric",
        "format": "json",
        "apiKey": "test-geoapify-key",
    }
    assert billed == [(SKU, 1)]


async def test_best_order_is_read_from_original_index(compute, routes_api, billed):
    """The indexes count the origin as 0 and are listed in travel order, not in request order."""
    stops = [GALLE | {"dwell_minutes": 5}, KANDY, ELLA]
    order = travel_order(0, 2, 3, 1, 4)
    routes_api.return_value = answer(geoapify_route(legs=4, waypoints=order))
    response = await compute(stops=stops, optimize_order=True)
    assert sent(routes_api)["optimize_stops"] == "true"
    route = response.json()["routes"][0]
    assert route["stop_order"] == [1, 2, 0]
    # The stay in Galle, now the last stop, delays only the final leg.
    times = [leg["eta"][11:19] for leg in route["legs"]]
    assert times == ["08:01:25", "08:01:50", "08:02:15", "08:07:40"]
    # Four legs, and a matrix of three by three stops.
    assert billed == [(SKU, 13)]


@pytest.mark.parametrize(
    "waypoints",
    [
        travel_order(0, 2, 1),  # one missing
        travel_order(0, 1, 1, 3),  # one repeated
        travel_order(1, 0, 2, 3),  # the origin moved
        travel_order(0, 1, 3, 2),  # the destination moved
        travel_order(),
        None,
    ],
)
async def test_an_unusable_order_is_502(compute, routes_api, waypoints):
    extra = {} if waypoints is None else {"waypoints": waypoints}
    routes_api.return_value = answer(geoapify_route(legs=3, **extra))
    response = await compute(stops=[GALLE, ELLA], optimize_order=True)
    assert response.status_code == 502


async def test_order_of_one_stop_is_not_optimised(compute, routes_api, billed):
    routes_api.return_value = answer(geoapify_route(legs=2))
    response = await compute(stops=[GALLE], optimize_order=True)
    assert "optimize_stops" not in sent(routes_api)
    assert response.json()["routes"][0]["stop_order"] == [0]
    assert billed == [(SKU, 2)]


@pytest.mark.parametrize(
    ("mode", "sent_mode", "avoid", "credits"),
    [
        ("DRIVE", "drive", "tolls|highways|ferries", 4),
        ("TWO_WHEELER", "motorcycle", "ferries", 2),
        ("BICYCLE", "bicycle", None, 1),
        ("WALK", "walk", None, 1),
    ],
)
async def test_modes_and_what_they_can_avoid(
    compute, routes_api, billed, mode, sent_mode, avoid, credits
):
    routes_api.return_value = answer(geoapify_route())
    await compute(travel_mode=mode, avoid={"tolls": True, "highways": True, "ferries": True})
    query = sent(routes_api)
    assert (query["mode"], query.get("avoid")) == (sent_mode, avoid)
    assert query["traffic"] == "approximated"
    assert billed == [(SKU, credits)]


async def test_steps_on_request(compute, routes_api):
    route = geoapify_route()
    route["legs"][0]["steps"].append({"distance": 0, "time": 0})
    routes_api.return_value = answer(route)
    response = await compute(include_steps=True)
    assert response.json()["routes"][0]["legs"][0]["steps"] == [
        {"instruction": "Turn left.", "distance_m": 50, "duration_s": 5}
    ]


async def test_equal_requests_share_a_cached_route(compute, routes_api, clock, billed, redis):
    routes_api.return_value = answer(geoapify_route(duration=600))
    assert (await compute()).json()["cached"] is False
    clock.now = NOW + timedelta(minutes=10)
    # A position a few metres away, another departure and other options of the answer.
    near = {"lat": COLOMBO["lat"] + 0.00004, "lng": COLOMBO["lng"]}
    again = (await compute(origin=near, include_steps=True)).json()
    assert again["cached"] is True
    assert again["computed_at"] == "2026-12-17T02:31:00Z"
    leg = again["routes"][0]["legs"][0]
    assert leg["eta"] == "2026-12-17T08:21:00+05:30"
    assert leg["steps"]
    assert routes_api.call_count == len(billed) == 1
    (key,) = [key for key in redis.data if key.startswith("cache:v1:route:")]
    assert redis.expiry[key] == 86_400


@pytest.mark.parametrize(
    "change",
    [{"destination": ELLA}, {"travel_mode": "WALK"}, {"avoid": {"tolls": True}}, {"stops": [ELLA]}],
)
async def test_other_requests_are_computed(compute, routes_api, change):
    routes_api.side_effect = [
        answer(geoapify_route()),
        answer(geoapify_route(legs=1 + len(change.get("stops", [])))),
    ]
    await compute()
    assert (await compute(**change)).json()["cached"] is False
    assert routes_api.call_count == 2


async def test_answers_must_not_be_stored_by_clients(compute, routes_api):
    routes_api.return_value = answer(geoapify_route())
    assert (await compute()).headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("reply", [answer(), refused(400)])
async def test_no_route_is_404(compute, routes_api, reply, billed):
    routes_api.return_value = reply
    response = await compute()
    assert (response.status_code, response.json()["type"]) == (404, "route_not_found")
    assert "secret detail" not in response.text


async def test_no_best_order_without_a_route(compute, routes_api):
    routes_api.return_value = answer()
    response = await compute(stops=[GALLE, ELLA], optimize_order=True)
    assert response.json()["type"] == "route_not_found"


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(500), httpx.Response(503), httpx.ReadTimeout("x"), httpx.ConnectError("x")],
)
async def test_temporary_failure_is_retried_once(compute, routes_api, failure, billed):
    routes_api.side_effect = [failure, answer(geoapify_route())]
    assert (await compute()).status_code == 200
    assert routes_api.call_count == 2
    assert len(billed) == 1


async def test_lasting_failure_is_502(compute, routes_api, billed):
    routes_api.return_value = httpx.Response(503)
    response = await compute()
    assert (response.status_code, response.json()["type"]) == (502, "provider_failed")
    assert routes_api.call_count == 2
    assert billed == []


async def test_slow_provider_is_cut_off(compute, routes_api, monkeypatch):
    attempts = []

    async def hang(_):
        attempts.append(1)
        await geoapify.asyncio.Event().wait()

    monkeypatch.setattr(geoapify, "_ATTEMPT_TIMEOUT_S", 0.02)
    routes_api.side_effect = hang
    assert (await compute()).status_code == 502
    assert len(attempts) == 2


async def test_exhausted_quota_is_503_without_retry(compute, routes_api):
    routes_api.return_value = refused(429)
    response = await compute()
    assert (response.status_code, response.json()["type"]) == (503, "quota_exhausted")
    assert routes_api.call_count == 1


@pytest.mark.parametrize("status", [401, 403])
async def test_a_refused_key_is_an_error_and_reveals_nothing(compute, routes_api, status, caplog):
    routes_api.return_value = refused(status)
    response = await compute()
    assert response.status_code == 502
    assert "secret detail" not in response.text + caplog.text
    assert routes_api.call_count == 1


@pytest.mark.parametrize(
    "reply",
    [
        answer(geoapify_route()),
        refused(401),
        httpx.Response(500),
        httpx.ConnectError(f"failed: {ROUTING_URL}?apiKey=test-geoapify-key"),
        httpx.Response(200, text="<html>"),
    ],
)
async def test_the_key_never_reaches_logs_or_answers(compute, routes_api, reply, caplog):
    """Geoapify takes the key in the address, which libraries like to log."""
    caplog.set_level("INFO")
    routes_api.side_effect = [reply, reply]
    response = await compute()
    assert "provider.call" in caplog.text
    assert "test-geoapify-key" not in caplog.text + response.text


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"results": [{"distance": 1}]}),
        httpx.Response(200, json={}),
        answer(geoapify_route(legs=2)),
    ],
)
async def test_unexpected_answer_is_502(compute, routes_api, reply):
    routes_api.return_value = reply
    assert (await compute()).status_code == 502


@pytest.mark.parametrize(
    ("change", "location"),
    [
        ({"origin": {"lat": 13.08, "lng": 80.27}}, "body.origin.lat"),
        ({"stops": [KANDY] * 9}, "body.stops"),
        ({"stops": [KANDY | {"dwell_minutes": -1}]}, "body.stops.0.dwell_minutes"),
        ({"travel_mode": "FLY"}, "body.travel_mode"),
        ({"departure_time": "2026-12-17T09:00:00"}, "body.departure_time"),
        ({"traffic": True}, "body.traffic"),
    ],
)
async def test_invalid_input(compute, routes_api, change, location):
    response = await compute(**change)
    assert response.status_code == 422
    assert any(item["location"].startswith(location) for item in response.json()["errors"])
    assert not routes_api.called


async def test_departure(compute, routes_api):
    routes_api.return_value = answer(geoapify_route())
    old = await compute(departure_time=(NOW - timedelta(minutes=6)).isoformat())
    assert (old.status_code, old.json()["type"]) == (422, "departure_in_past")
    slightly_old = await compute(departure_time=(NOW - timedelta(minutes=4)).isoformat())
    assert slightly_old.json()["departure_time"] == "2026-12-17T02:31:00Z"
    later = await compute(departure_time="2026-12-18T09:00:00+05:30")
    assert later.json()["routes"][0]["legs"][0]["eta"] == "2026-12-18T09:01:40+05:30"


async def test_sign_in_is_required(client):
    assert (await client.post("/v1/routes/compute", json=TRIP)).status_code == 401


async def test_route_limit_applies(compute, routes_api):
    routes_api.return_value = answer(geoapify_route())
    responses = [await compute() for _ in range(31)]
    assert [r.status_code for r in responses] == [200] * 30 + [429]
