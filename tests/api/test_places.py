"""
Module: test_places.py

Description:
    Place search and details against mocked Geoapify endpoints. The search in our own places
    runs against the real tables in tests/db/test_place_search.py.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import uuid
from types import SimpleNamespace

import httpx
import pytest
import respx

from app.services import geoapify, places, usage
from tests.geoapify import (
    AUTOCOMPLETE_URL,
    DETAILS_URL,
    ELLA_ROCK,
    PLACE,
    PLACE_ID,
    SUGGESTIONS,
    refused,
    sent,
)

OWN = {
    "id": uuid.UUID("00000000-0000-4000-8000-000000000002"),
    "name": "Ella Rock",
    "category": "hike",
    "district": "Badulla",
    "lat": 6.857,
    "lng": 81.047,
}


@pytest.fixture(autouse=True)
def billed(monkeypatch):
    events = []

    async def insert(_, user_id, endpoint, batch):
        events.extend(batch)

    monkeypatch.setattr(usage, "insert_usage", insert)
    monkeypatch.setattr(geoapify.random, "uniform", lambda *_: 0)
    return events


@pytest.fixture(autouse=True)
def own(monkeypatch):
    """Answer the query for our own places, and remember what was asked."""
    recorded = SimpleNamespace(rows=[], calls=[])

    async def search(_, *arguments):
        recorded.calls.append(arguments)
        return recorded.rows

    monkeypatch.setattr(places.queries, "search_places", search)
    return recorded


@pytest.fixture
def search_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(AUTOCOMPLETE_URL).respond(json=SUGGESTIONS)


@pytest.fixture
def place_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(DETAILS_URL).respond(json=PLACE)


@pytest.fixture
def get(client, auth):
    async def call(path, **params):
        return await client.get(f"/v1/places/{path}", params=params, headers=auth.headers)

    return call


async def test_own_places_and_suggestions(get, search_api, billed, own):
    own.rows = [OWN]
    response = await get("autocomplete", q="ella")
    assert response.status_code == 200
    assert response.json() == {
        "own_places": [OWN | {"id": str(OWN["id"])}],
        "suggestions": [
            {
                "provider_place_id": PLACE_ID,
                "main_text": "Ella Rock",
                "secondary_text": "Ella, Badulla District, Sri Lanka",
                "lat": 6.857,
                "lng": 81.047,
                "types": ["amenity"],
            },
            {
                "provider_place_id": "51second0000",
                "main_text": "Ella Road",
                "secondary_text": "Badulla, Sri Lanka",
                "lat": 6.98,
                "lng": 81.05,
                "types": ["street"],
            },
        ],
    }
    assert billed == [("geoapify.autocomplete", 1)]


async def test_request_is_limited_to_sri_lanka_and_hides_the_position(get, search_api, own):
    await get("autocomplete", q=" Ella  ROCK ", lat=6.92712, lng=79.86124, language="ta")
    assert sent(search_api) == {
        "text": "Ella ROCK",
        "lang": "ta",
        "filter": "countrycode:lk",
        "limit": "5",
        "format": "json",
        "bias": "proximity:79.9,6.9",
        "apiKey": "test-geoapify-key",
    }
    assert own.calls == [("ella rock", (6.92712, 79.86124), "ta", 5)]


async def test_own_places_are_searched_without_joiners(get, search_api, own):
    # The vowel is typed as two letters here, and the first word with a joiner.
    await get("autocomplete", q="ශ්\u200dරී ප\u0ddc\u0dca")
    typed = own.calls[0][0]
    assert typed == "ශ්රී ප\u0ddd"
    assert sent(search_api)["text"] == "ශ්\u200dරී ප\u0ddd"


async def test_repeated_searches_are_cached(get, search_api, billed, redis):
    for query in ("Ella", "ella ", "ELLA"):
        response = await get("autocomplete", q=query, lat=6.91, lng=79.86)
        assert response.headers["Cache-Control"] == "no-store"
        assert len(response.json()["suggestions"]) == 2
    assert search_api.call_count == len(billed) == 1
    (key,) = [key for key in redis.data if key.startswith("cache:v1:suggestions:")]
    assert redis.expiry[key] == 7 * 86_400
    await get("autocomplete", q="ella", lat=6.91, lng=79.86, language="si")
    await get("autocomplete", q="ella", lat=7.3, lng=80.6)
    assert search_api.call_count == 3


async def test_nothing_found(get, search_api):
    search_api.respond(json={"results": []})
    assert (await get("autocomplete", q="zzzz")).json() == {"own_places": [], "suggestions": []}


class TestConfidence:
    """Weak suggestions are left out, with a separate threshold for searches in Sinhala."""

    @pytest.fixture
    def settings(self, settings):
        return settings.model_copy(
            update={"suggestion_min_confidence": 0.5, "suggestion_min_confidence_sinhala": 1}
        )

    @pytest.fixture(autouse=True)
    def rated(self, search_api):
        ranks = [{"confidence": value} for value in (1, 0.95, 0.5, 0.49, 0)] + [{}]
        search_api.respond(
            json={
                "results": [
                    ELLA_ROCK | {"name": str(rank.get("confidence")), "rank": rank}
                    for rank in ranks
                ]
            }
        )

    @pytest.mark.parametrize(
        ("query", "shown"),
        [
            ("ella", ["1", "0.95", "0.5"]),
            ("கண்டி", ["1", "0.95", "0.5"]),
            ("ඇල්ල", ["1"]),
            ("Hotel ඇල්ල", ["1"]),
        ],
    )
    async def test_threshold_follows_the_script_of_the_query(self, get, query, shown):
        # The language of the app does not matter: many people type in another one.
        for language in ("en", "si"):
            found = await get("autocomplete", q=query, language=language)
            assert [item["main_text"] for item in found.json()["suggestions"]] == shown

    async def test_a_new_threshold_applies_to_cached_answers(self, get, app, search_api):
        await get("autocomplete", q="ella")
        service = app.state.resources.places
        service._settings = service._settings.model_copy(update={"suggestion_min_confidence": 1})
        assert len((await get("autocomplete", q="ella")).json()["suggestions"]) == 1
        assert search_api.call_count == 1


async def test_all_suggestions_are_shown_by_default(get, search_api):
    weak = ELLA_ROCK | {"rank": {"confidence": 0}}
    search_api.respond(json={"results": [weak]})
    assert len((await get("autocomplete", q="ඇල්ල")).json()["suggestions"]) == 1


@pytest.mark.parametrize(
    "params",
    [
        {"q": "e"},
        {"q": "   e   "},
        {"q": "e" * 101},
        {"q": "el\x00la"},
        {"q": "ella", "lat": 6.9},
        {"q": "ella", "lat": 13.1, "lng": 80.3},
        {"q": "ella", "language": "de"},
    ],
)
async def test_invalid_search(get, search_api, params):
    assert (await get("autocomplete", **params)).status_code == 422
    assert not search_api.called


async def test_details(get, place_api, billed, redis):
    for _ in range(2):
        response = await get(PLACE_ID, language="ta")
        assert response.json() == {
            "provider_place_id": PLACE_ID,
            "name": "Ella Rock",
            "address": "Ella Rock, Ella, Badulla District, Sri Lanka",
            "lat": 6.857,
            "lng": 81.047,
            "types": ["natural", "natural.mountain.peak"],
        }
        assert response.headers["Cache-Control"] == "no-store"
    assert sent(place_api) == {"id": PLACE_ID, "lang": "ta", "apiKey": "test-geoapify-key"}
    assert billed == [("geoapify.place_details", 1)]
    assert place_api.call_count == 1
    (key,) = [key for key in redis.data if key.startswith("cache:v1:place-details:")]
    assert redis.expiry[key] == 30 * 86_400


@pytest.mark.parametrize(
    "reply", [refused(400), refused(404), httpx.Response(200, json={"features": []})]
)
async def test_unknown_place(get, place_api, reply):
    place_api.return_value = reply
    response = await get(PLACE_ID)
    assert (response.status_code, response.json()["type"]) == (404, "place_not_found")


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        (httpx.Response(403, text="no json"), 502),
        (httpx.Response(200, json={"features": [{"properties": {"name": "x"}}]}), 502),
        (httpx.Response(429), 503),
        (httpx.Response(500), 502),
    ],
)
async def test_provider_failures(get, place_api, reply, status):
    place_api.return_value = reply
    assert (await get(PLACE_ID)).status_code == status


async def test_place_id_is_checked(get, place_api):
    for path in ("short", "abcdefghijk%2F..%2Fother", "abcdefghijk%3Ffields=*", "a" * 1001):
        assert (await get(path)).status_code in (404, 422)
    assert not place_api.called
    # Longer than those of other providers.
    assert (await get("5" * 304)).status_code == 200


async def test_sign_in_is_required(client):
    place = uuid.uuid4()
    assert (await client.get("/v1/places/autocomplete?q=ella")).status_code == 401
    assert (await client.get(f"/v1/places/{PLACE_ID}")).status_code == 401
    assert (await client.post(f"/v1/places/{place}/reviews", json={})).status_code == 401
