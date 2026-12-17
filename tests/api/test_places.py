"""
Module: test_places.py

Description:
    Place search and details against a mocked Places API.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

import httpx
import pytest
import respx

from app.services import google, usage
from tests.google import (
    AUTOCOMPLETE_URL,
    PLACE,
    PLACE_ID,
    PLACE_URL,
    SUGGESTIONS,
    rejected,
    sent,
)

SESSION = "0b2f6a1e-3c4d-4e5f-8a9b-0c1d2e3f4a5b"


@pytest.fixture(autouse=True)
def billed(monkeypatch):
    events = []

    async def insert(_, user_id, endpoint, batch):
        events.extend(batch)

    monkeypatch.setattr(usage, "insert_usage", insert)
    monkeypatch.setattr(google.random, "uniform", lambda *_: 0)
    return events


@pytest.fixture
def search_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.post(AUTOCOMPLETE_URL).respond(json=SUGGESTIONS)


@pytest.fixture
def place_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(PLACE_URL).respond(json=PLACE)


@pytest.fixture
def get(client, auth):
    async def call(path, **params):
        return await client.get(f"/v1/places/{path}", params=params, headers=auth.headers)

    return call


async def test_suggestions(get, search_api, billed):
    response = await get("autocomplete", q="ella")
    assert response.status_code == 200
    assert response.json()["suggestions"] == [
        {
            "google_place_id": PLACE_ID,
            "main_text": "Ella Rock",
            "secondary_text": "Ella, Sri Lanka",
            "types": ["tourist_attraction"],
        },
        {
            "google_place_id": "ChIJsecond0000",
            "main_text": "Ella",
            "secondary_text": "",
            "types": [],
        },
    ]
    assert billed == [("places.autocomplete", 1)]


async def test_request_is_limited_to_sri_lanka_and_hides_the_exact_position(get, search_api):
    await get("autocomplete", q=" Ella  ROCK ", lat=6.92712, lng=79.86124, session_token=SESSION)
    assert sent(search_api) == {
        "input": "Ella ROCK",
        "includedRegionCodes": ["lk"],
        "languageCode": "en",
        "locationBias": {
            "circle": {"center": {"latitude": 6.93, "longitude": 79.86}, "radius": 50000.0}
        },
        "sessionToken": SESSION,
    }


async def test_every_search_reaches_google(get, search_api, billed, redis):
    for _ in range(2):
        response = await get("autocomplete", q="Ella", session_token=SESSION)
        assert response.headers["Cache-Control"] == "no-store"
    assert search_api.call_count == len(billed) == 2
    assert all(isinstance(value, int) for value in redis.data.values())


async def test_nothing_found(get, search_api):
    search_api.respond(json={})
    assert (await get("autocomplete", q="zzzz")).json() == {"suggestions": []}


@pytest.mark.parametrize(
    "params",
    [
        {"q": "e"},
        {"q": "   e   "},
        {"q": "e" * 101},
        {"q": "el\x00la"},
        {"q": "ella", "lat": 6.9},
        {"q": "ella", "lat": 13.1, "lng": 80.3},
        {"q": "ella", "session_token": "has space"},
        {"q": "ella", "language": "de"},
    ],
)
async def test_invalid_search(get, search_api, params):
    assert (await get("autocomplete", **params)).status_code == 422
    assert not search_api.called


async def test_details(get, place_api, billed):
    response = await get(PLACE_ID, session_token=SESSION, language="ta")
    assert response.json() == {
        "google_place_id": PLACE_ID,
        "name": "Ella Rock",
        "address": "Ella, Sri Lanka",
        "lat": 6.857,
        "lng": 81.047,
        "types": ["tourist_attraction"],
        "maps_url": "https://maps.google.com/?cid=1",
    }
    request = place_api.calls.last.request
    assert dict(request.url.params) == {
        "languageCode": "ta",
        "regionCode": "lk",
        "sessionToken": SESSION,
    }
    mask = request.headers["X-Goog-FieldMask"]
    # These fields would raise the price of every call.
    assert not any(field in mask for field in ("rating", "OpeningHours", "Phone", "*"))
    assert response.headers["Cache-Control"] == "no-store"
    # A search that ends here is billed in the highest tier, whatever the fields.
    assert billed == [("places.details.enterprise_atmosphere", 1)]
    await get(PLACE_ID, language="ta")
    assert billed[1:] == [("places.details.pro", 1)]
    assert place_api.call_count == 2


@pytest.mark.parametrize("status", [400, 404])
async def test_unknown_place(get, place_api, billed, status):
    place_api.return_value = rejected(status, "NOT_FOUND")
    response = await get(PLACE_ID)
    assert (response.status_code, response.json()["type"]) == (404, "place_not_found")
    assert billed == []


async def test_invalid_key_is_not_mistaken_for_an_unknown_place(get, place_api, caplog):
    place_api.return_value = rejected(400, "API_KEY_INVALID")
    response = await get(PLACE_ID)
    assert response.status_code == 502
    assert "secret detail" not in response.text + caplog.text
    assert "API_KEY_INVALID" in caplog.text


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        (httpx.Response(403, text="no json"), 502),
        (httpx.Response(200, json={"id": PLACE_ID}), 502),
        (httpx.Response(429), 503),
        (httpx.Response(500), 502),
    ],
)
async def test_provider_failures(get, place_api, reply, status):
    place_api.return_value = reply
    assert (await get(PLACE_ID)).status_code == status


async def test_place_id_cannot_alter_the_url(get, place_api):
    for path in ("short", "abcdefghijk%2F..%2Fother", "abcdefghijk%3Ffields=*"):
        assert (await get(path)).status_code in (404, 422)
    assert not place_api.called


async def test_sign_in_is_required(client):
    place = uuid.uuid4()
    assert (await client.get("/v1/places/autocomplete?q=ella")).status_code == 401
    assert (await client.get(f"/v1/places/{PLACE_ID}")).status_code == 401
    assert (await client.post(f"/v1/places/{place}/reviews", json={})).status_code == 401
