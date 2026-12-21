"""
Module: test_smoke_explore.py

Description:
    The script for real requests must not print secrets and must state its price correctly. All
    requests are answered here, none leaves the machine.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import httpx
import pytest

from scripts import smoke_explore
from scripts.smoke_explore import TOWNS, Smoke, credits_for, distance_km, is_known

KEY = "secret-key"
CONTACT = "someone@example.com"


@pytest.fixture(autouse=True)
def without_pauses(monkeypatch):
    monkeypatch.setattr(smoke_explore, "_PAUSE_S", 0)


def smoke_with(handler) -> Smoke:
    return Smoke(httpx.Client(transport=httpx.MockTransport(handler)), KEY, CONTACT)


@pytest.mark.parametrize(("limit", "expected"), [(1, 1), (20, 1), (21, 3), (40, 3), (100, 6)])
def test_price_is_the_higher_of_the_two_published_ones(limit, expected):
    assert credits_for(limit) == expected


def test_distance_between_kandy_and_ella():
    ella, kandy = TOWNS[0], TOWNS[1]
    assert distance_km(kandy.lat, kandy.lng, ella) == pytest.approx(65.6, abs=0.5)


def test_known_places_have_an_entry_elsewhere():
    assert is_known({"datasource": {"raw": {"wikidata": "Q1"}}})
    assert not is_known({"datasource": {"raw": {"name": "Temple"}}})
    assert not is_known({})


def test_places_accept_a_number_as_name_and_hide_the_key(capsys):
    place = {"name": 111, "lat": 6.9, "lon": 81.0, "categories": [KEY]}

    def answer(request):
        assert request.url.params["apiKey"] == KEY
        return httpx.Response(200, json={"features": [{"properties": place}]})

    smoke = smoke_with(answer)
    smoke.places()
    output = capsys.readouterr().out
    assert smoke.failures == 0
    assert smoke.credits == 132
    assert "111" in output
    assert KEY not in output


def test_weather_says_who_asks_and_hides_the_contact(capsys):
    agents = []

    def answer(request):
        agents.append(request.headers["User-Agent"])
        step = {
            "time": "2026-12-21T06:00:00Z",
            "data": {
                "instant": {"details": {"air_temperature": 27.5}},
                "next_1_hours": {
                    "summary": {"symbol_code": "rain"},
                    "details": {"precipitation_amount": 1.2},
                },
            },
        }
        properties = {"meta": {"units": {"by": CONTACT}}, "timeseries": [step]}
        return httpx.Response(200, json={"properties": properties})

    smoke = smoke_with(answer)
    smoke.weather()
    output = capsys.readouterr().out
    assert set(agents) == {f"Serisara/1.0 {CONTACT}"}
    assert "'next_1_hours.precipitation_amount': 1" in output
    assert CONTACT not in output


def test_failures_are_counted_without_the_address(capsys):
    def fail(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")

    smoke = smoke_with(fail)
    smoke.places()
    output = capsys.readouterr().out
    assert smoke.failures == len(TOWNS) * len(smoke_explore.CATEGORIES) + 2
    assert "ConnectError" in output
    assert KEY not in output


@pytest.mark.parametrize("option", ["--places-only", "--weather-only"])
def test_nothing_is_sent_without_its_setting(monkeypatch, option):
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    monkeypatch.delenv("MET_NORWAY_CONTACT", raising=False)
    monkeypatch.setattr("sys.argv", ["smoke_explore", option])
    with pytest.raises(SystemExit, match="Skipped"):
        smoke_explore.main()
