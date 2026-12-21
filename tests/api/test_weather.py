"""
Module: test_weather.py

Description:
    Weather endpoints with a stubbed MET Norway.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from app.api.resources import build_resources, publish_resources
from app.core import ratelimit
from app.services import met_norway, weather
from app.services.weather import _condition, _rain_level
from tests.met_norway import FORECAST_URL, forecast

COLOMBO = {"lat": 6.9271, "lng": 79.8612}
KANDY = {"lat": 7.2906, "lng": 80.6337}
# 10:40 UTC is 16:10 in Sri Lanka.
NOW = datetime(2026, 12, 21, 10, 40, tzinfo=UTC)
START = NOW.replace(minute=0)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Let the test set the time of the two weather modules."""
    state = {"now": NOW}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return state["now"].astimezone(tz)

    monkeypatch.setattr(weather, "datetime", Clock)
    monkeypatch.setattr(met_norway, "datetime", Clock)
    return state


@pytest.fixture
def met():
    with respx.mock(assert_all_called=False) as router:
        yield router.get(FORECAST_URL).mock(return_value=forecast(START))


async def read(client, **point):
    return await client.get("/v1/weather", params=point or COLOMBO)


async def summaries(client, *points):
    return await client.post("/v1/weather/summaries", json={"points": list(points)})


async def test_weather_now_works_for_guests(client, met):
    response = await read(client)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["current"] == {
        "time": "2026-12-21T15:30:00+05:30",
        "is_day": True,
        "temperature_c": 28.9,
        "condition": "partly_cloudy",
        "rain_mm": 0.0,
        "rain_level": "none",
        "feels_like_c": 32.9,
        "wind_kmh": 18,
        "humidity_percent": 72,
        "uv_index": 2.2,
    }


async def test_hours_and_days(client, met):
    body = (await read(client)).json()
    assert len(body["hours"]) == 24
    assert [hour["is_day"] for hour in body["hours"][:4]] == [True, True, True, False]
    days = body["days"]
    assert [day["date"] for day in days] == [f"2026-12-{day}" for day in range(21, 28)]
    assert days[0]["sunrise"].startswith("2026-12-21T06:1")
    assert days[0]["sunset"].startswith("2026-12-21T17:5") or days[0]["sunset"].startswith(
        "2026-12-21T18:0"
    )
    # The symbol for 12 hours from dawn on, not one of a single hour.
    assert (days[1]["condition"], days[1]["uv_index_max"]) == ("rain", 2.2)
    late = days[5]
    assert (late["temperature_min_c"], late["temperature_max_c"]) == (23.5, 31.5)
    assert (late["rain_mm"], late["uv_index_max"]) == (24.0, None)


async def test_the_provider_learns_the_area_and_our_contact_only(client, met):
    await read(client)
    request = met.calls.last.request
    assert dict(request.url.params) == {"lat": "6.95", "lon": "79.85"}
    assert request.headers["User-Agent"] == "Serisara/1.0 https://contact.test"


async def test_neighbours_share_a_forecast_for_three_hours(client, met, clock, redis):
    await read(client)
    await read(client, lat=6.94, lng=79.87)
    assert met.call_count == 1
    assert list(redis.expiry.values()) == [12 * 3600]
    clock["now"] += timedelta(hours=3, minutes=1)
    await read(client)
    assert met.call_count == 2


async def test_a_later_expiry_of_the_provider_wins(client, met, clock):
    met.mock(return_value=forecast(START, expires="Mon, 21 Dec 2026 15:40:00 GMT"))
    await read(client)
    clock["now"] += timedelta(hours=4)
    await read(client)
    assert met.call_count == 1


async def test_an_unchanged_forecast_is_kept(client, met, clock):
    changed = "Mon, 21 Dec 2026 10:00:00 GMT"
    met.mock(return_value=forecast(START, last_modified=changed))
    await read(client)
    met.mock(return_value=httpx.Response(304))
    clock["now"] += timedelta(hours=4)
    response = await read(client)
    assert met.calls.last.request.headers["If-Modified-Since"] == changed
    assert response.json()["current"]["time"] == "2026-12-21T19:30:00+05:30"
    clock["now"] += timedelta(hours=1)
    await read(client)
    assert met.call_count == 2


async def test_an_old_forecast_helps_while_the_provider_is_down(client, met, clock):
    await read(client)
    met.mock(side_effect=httpx.ConnectError("down"))
    clock["now"] += timedelta(hours=5)
    response = await read(client)
    assert response.status_code == 200
    assert response.json()["current"]["time"] == "2026-12-21T20:30:00+05:30"


@pytest.mark.parametrize(
    "failure",
    [
        {"side_effect": httpx.ConnectError("down")},
        {"return_value": httpx.Response(500)},
        {"return_value": httpx.Response(304)},
        {"return_value": httpx.Response(200, text="<html>")},
        {"return_value": httpx.Response(200, json={"properties": {}})},
    ],
)
async def test_no_forecast_is_a_clear_answer(client, met, failure):
    met.mock(**failure)
    response = await read(client)
    assert (response.status_code, response.json()["type"]) == (503, "weather_unavailable")
    assert (await summaries(client, COLOMBO)).json() == {"summaries": [None]}


async def test_a_slow_provider_does_not_hold_up_the_answer(client, met, monkeypatch):
    monkeypatch.setattr(met_norway, "_TIMEOUT_S", 0.01)

    async def slow(_: httpx.Request) -> httpx.Response:
        await met_norway.asyncio.sleep(5)
        return forecast(START)

    met.mock(side_effect=slow)
    assert (await read(client)).status_code == 503


@pytest.mark.parametrize("status", [403, 429])
async def test_a_refusal_stops_all_requests_for_a_while(client, met, redis, status):
    met.mock(return_value=httpx.Response(status))
    await read(client)
    met.mock(return_value=forecast(START))
    assert (await read(client, **KANDY)).status_code == 503
    assert met.call_count == 1
    assert list(redis.expiry.values()) == [600]


async def test_a_deprecated_version_is_logged(client, met, caplog):
    answer = forecast(START)
    met.mock(return_value=httpx.Response(203, content=answer.content))
    assert (await read(client)).status_code == 200
    events = [record.msg["event"] for record in caplog.records if isinstance(record.msg, dict)]
    assert "provider.deprecated" in events


async def test_logs_contain_neither_the_contact_nor_the_place(client, met, caplog):
    await read(client)
    met.mock(side_effect=httpx.ConnectError("https://contact.test"))
    await read(client, **KANDY)
    text = " ".join(str(record.msg) for record in caplog.records)
    assert "provider.call" in text
    for secret in ("contact.test", "6.95", "79.85", "6.92"):
        assert secret not in text


async def test_nothing_is_asked_without_a_contact(app, client, met, settings, redis, db):
    async with httpx.AsyncClient() as http:
        changed = settings.model_copy(update={"met_norway_contact": None})
        publish_resources(app, build_resources(changed, http, redis, db))
        assert (await read(client)).status_code == 503
    assert not met.called


async def test_nothing_is_asked_while_requests_cannot_be_counted(client, met, redis):
    redis.error = httpx.ConnectError("down")
    assert (await read(client)).status_code == 503
    assert not met.called


async def test_too_many_requests_in_one_second_wait_for_the_next(client, met, monkeypatch):
    second = {"now": 1_800_000_000.0}
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        second["now"] += max(1, seconds)

    monkeypatch.setattr("upstash_ratelimit.limiter.now_ms", lambda: int(second["now"] * 1000))
    monkeypatch.setattr(ratelimit.time, "time", lambda: second["now"])
    monkeypatch.setattr(ratelimit.asyncio, "sleep", sleep)
    points = [{"lat": 6.0 + number / 10, "lng": 80.5} for number in range(15)]
    body = (await summaries(client, *points)).json()
    assert all(body["summaries"])
    assert met.call_count == 15
    assert waits


async def test_summaries_ask_once_per_area(client, met):
    body = (await summaries(client, COLOMBO, KANDY, COLOMBO)).json()
    assert met.call_count == 2
    assert body["summaries"][0] == body["summaries"][2]
    assert body["summaries"][0] == {
        "time": "2026-12-21T15:30:00+05:30",
        "is_day": True,
        "temperature_c": 28.9,
        "condition": "partly_cloudy",
        "rain_mm": 0.0,
        "rain_level": "none",
        "hours": 1,
    }


async def test_summary_at_a_planned_time(client, met):
    # Halfway between 05:30 (24 degrees) and 11:30 (30 degrees).
    planned = {**COLOMBO, "time": "2026-12-26T08:30:00+05:30"}
    [summary] = (await summaries(client, planned)).json()["summaries"]
    assert (summary["temperature_c"], summary["hours"]) == (27.0, 6)
    assert (summary["condition"], summary["rain_level"]) == ("heavy_rain", "heavy")
    assert summary["is_day"] is True


@pytest.mark.parametrize("time", ["2026-12-21T08:00:00+05:30", "2027-01-09T08:00:00+05:30"])
async def test_no_summary_outside_the_forecast(client, met, time):
    assert (await summaries(client, {**COLOMBO, "time": time})).json() == {"summaries": [None]}


@pytest.mark.parametrize("points", [[], [COLOMBO] * 21, [{"lat": 51.5, "lng": 0.1}]])
async def test_bad_points_are_refused(client, met, points):
    assert (await summaries(client, *points)).status_code == 422
    assert not met.called


async def test_a_place_outside_sri_lanka_is_refused(client, met):
    assert (await read(client, lat=51.5, lng=0.1)).status_code == 422


@pytest.mark.parametrize(
    ("symbol", "rain_mm", "condition", "level"),
    [
        ("clearsky_night", 0, "clear", "none"),
        ("fair_day", 0, "mostly_clear", "none"),
        ("cloudy", 0.3, "cloudy", "light"),
        ("fog", 0, "fog", "none"),
        ("lightrainshowers_day", 0.4, "light_rain", "light"),
        ("rain", 2, "rain", "moderate"),
        ("heavyrainshowers_night", 9, "heavy_rain", "heavy"),
        ("rainandthunder", 4, "thunderstorm", "moderate"),
        ("lightssleetshowersandthunder_day", 1, "thunderstorm", "light"),
        ("somethingnew", 0, "cloudy", "none"),
    ],
)
def test_symbols(symbol, rain_mm, condition, level):
    assert (_condition(symbol), _rain_level(symbol, rain_mm)) == (condition, level)
