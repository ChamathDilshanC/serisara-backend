"""
Module: test_explore.py

Description:
    Places to explore, with a mocked Geoapify. The query for our own places runs against the
    real tables in tests/db/test_explore.py.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import uuid
from types import SimpleNamespace

import httpx
import pytest
import respx

from app.api.resources import build_resources, publish_resources
from app.schemas.explore import ExploreCategory
from app.services import discover, geoapify, usage
from app.services.explore import _category
from tests.geoapify import ELLA, PLACES_URL, found, places_answer, refused, sent

OWN = {
    "id": uuid.UUID("00000000-0000-4000-8000-000000000002"),
    "name": "Ella Rock",
    "description": None,
    "category": "hike",
    "lat": 6.857,
    "lng": 81.047,
    "district": "Badulla",
    "google_place_id": None,
    "is_hidden_gem": True,
    "photo_path": None,
    "distance_m": 1080,
    "visit_minutes": 180,
    "rating": None,
    "reviews_count": 0,
    "all_names": ["Ella Rock", "ඇල්ල ගල"],
}


@pytest.fixture(autouse=True)
def billed(monkeypatch):
    events = []

    async def insert(_, user_id, endpoint, batch):
        events.extend((endpoint, *event) for event in batch)

    monkeypatch.setattr(usage, "insert_usage", insert)
    monkeypatch.setattr(geoapify.random, "uniform", lambda *_: 0)
    return events


@pytest.fixture(autouse=True)
def own(monkeypatch):
    recorded = SimpleNamespace(rows=[OWN], calls=[])

    async def fetch(_, *arguments):
        recorded.calls.append(arguments)
        return recorded.rows

    monkeypatch.setattr(discover.queries, "fetch_own_places", fetch)
    return recorded


@pytest.fixture
def provider():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(PLACES_URL).mock(
            return_value=places_answer(
                found("Little Adam's Peak", 6.868, 81.062, "natural.mountain.peak"),
                found("Rawana Ella Falls", 6.845, 81.054, "natural.water.whitewater"),
            )
        )


@pytest.fixture
def explore(client, auth):
    async def call(headers=auth.headers, **params):
        return await client.get("/v1/explore", params={**ELLA, **params}, headers=headers)

    return call


async def test_own_places_and_those_of_the_provider(explore, provider, billed, own):
    response = await explore()
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert body["provider_status"] == "ok"
    assert [place["name"] for place in body["own_places"]] == ["Ella Rock"]
    assert body["own_places"][0]["photo_url"] is None
    assert "all_names" not in body["own_places"][0]
    assert body["places"][0] == {
        "provider_place_id": "id-Little Adam's Peak",
        "name": "Little Adam's Peak",
        "category": "hike",
        "lat": 6.868,
        "lng": 81.062,
        "distance_m": 1706,
        "is_known": False,
    }
    assert body["places"][1]["category"] == "waterfall"
    assert own.calls == [(6.8667, 81.0466, 10_000, None, "en")]
    assert billed == [("explore", "geoapify.places", 3)]


async def test_the_provider_learns_only_the_rounded_centre(explore, provider):
    await explore(category="waterfall")
    query = sent(provider)
    assert query.pop("apiKey")
    assert query == {
        "categories": "natural.water.whitewater",
        "filter": "circle:81.05,6.87,10000",
        "limit": "40",
        "lang": "en",
    }


async def test_temples_are_searched_nearest_first(explore, provider):
    await explore(category="temple")
    assert sent(provider)["bias"] == "proximity:81.05,6.87"


async def test_a_search_for_everything_leaves_out_temples_and_town_parks(explore, provider):
    await explore()
    keys = sent(provider)["categories"].split(",")
    assert "tourism.attraction" in keys
    assert "beach" in keys
    assert not {"religion.place_of_worship", "leisure.park"} & set(keys)


@pytest.mark.parametrize(
    ("radius", "limit", "credits", "parks"),
    [(5, "40", 3, True), (10, "40", 3, True), (25, "60", 4, False), (50, "100", 6, False)],
)
async def test_wide_searches(explore, provider, billed, radius, limit, credits, parks):
    await explore(radius_km=radius, category="nature")
    query = sent(provider)
    assert query["limit"] == limit
    assert query["filter"].endswith(f",{radius}000")
    assert ("leisure.park" in query["categories"]) is parks
    assert billed == [("explore", "geoapify.places", credits)]


async def test_guests_get_our_own_places(explore, provider):
    body = (await explore(headers={})).json()
    assert body["provider_status"] == "sign_in_required"
    assert len(body["own_places"]) == 1
    assert body["places"] == []
    assert not provider.called


async def test_neighbours_share_an_answer_in_all_languages(explore, provider, redis, billed):
    provider.mock(
        return_value=places_answer(
            found("Rawana", 6.845, 81.054, raw={"name:si": "රාවණා ඇල්ල", "name:en": "Rawana Falls"})
        )
    )
    english = await explore(lat=6.8690, lng=81.0490)
    sinhala = await explore(lat=6.8711, lng=81.0511, language="si")
    tamil = await explore(language="ta")
    names = [answer.json()["places"][0]["name"] for answer in (english, sinhala, tamil)]
    assert names == ["Rawana Falls", "රාවණා ඇල්ල", "Rawana"]
    distances = [answer.json()["places"][0]["distance_m"] for answer in (english, sinhala)]
    assert distances[0] != distances[1]
    assert provider.call_count == 1
    assert len(billed) == 1
    kept = [ttl for key, ttl in redis.expiry.items() if ":explore:" in key]
    assert kept == [30 * 86_400]


async def test_what_is_not_worth_a_visit_is_left_out(explore, provider):
    provider.mock(
        return_value=places_answer(
            found(None, 6.86, 81.04),
            found("View point", 6.861, 81.041, "tourism.attraction.viewpoint"),
            found("A statue", 6.862, 81.042, "tourism.attraction", "tourism.attraction.artwork"),
            found(1959, 6.863, 81.043),
            # Inside the circle around the rounded centre, but too far from the user.
            found("Beyond", 6.9600, 81.05),
        )
    )
    body = (await explore()).json()
    assert [place["name"] for place in body["places"]] == ["1959"]


async def test_duplicates_are_shown_once(explore, provider):
    provider.mock(
        return_value=places_answer(
            found("Ella Rock Peak", 6.8571, 81.0471),
            found("Demodara Nine Arch Bridge", 6.8770, 81.0610),
            found("Demodora Nine Arch Bridge", 6.8772, 81.0608, raw={"wikidata": "Q1"}),
        )
    )
    body = (await explore()).json()
    assert [(item["name"], item["is_known"]) for item in body["places"]] == [
        ("Demodora Nine Arch Bridge", True)
    ]


async def test_a_park_with_two_entries_is_shown_once(explore, provider):
    name = "Udawalawe National Park"
    provider.mock(
        return_value=places_answer(
            found(name, 6.86, 81.04, "national_park"), found(name, 6.88, 81.04, "national_park")
        )
    )
    assert len((await explore(category="nature")).json()["places"]) == 1


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (httpx.Response(500), "unavailable"),
        (refused(401), "unavailable"),
        (httpx.Response(200, json={"features": [{}]}), "unavailable"),
        (refused(429), "limit_reached"),
    ],
)
async def test_own_places_stay_when_the_provider_fails(explore, provider, failure, status):
    provider.mock(return_value=failure)
    response = await explore()
    assert response.status_code == 200
    assert response.json()["provider_status"] == status
    assert len(response.json()["own_places"]) == 1


async def test_own_places_stay_when_the_credits_are_used_up(
    app, explore, provider, settings, redis, db
):
    changed = settings.model_copy(update={"geoapify_credits_per_user_per_day": 5})
    async with httpx.AsyncClient() as http:
        publish_resources(app, build_resources(changed, http, redis, db))
        assert (await explore()).json()["provider_status"] == "ok"
        body = (await explore(category="beach")).json()
    assert (body["provider_status"], len(body["own_places"])) == ("limit_reached", 1)
    assert provider.call_count == 1


async def test_own_places_stay_when_credits_cannot_be_counted(explore, provider, redis):
    redis.error = httpx.ConnectError("down")
    response = await explore()
    assert (response.status_code, response.json()["provider_status"]) == (200, "unavailable")
    assert not provider.called


@pytest.mark.parametrize("params", [{"radius_km": 7}, {"category": "food"}, {"lat": 51.5}])
async def test_bad_input(explore, provider, params):
    assert (await explore(**params)).status_code == 422
    assert not provider.called


@pytest.mark.parametrize(
    ("keys", "category"),
    [
        (["tourism.attraction", "natural.water.whitewater"], ExploreCategory.WATERFALL),
        (["tourism.attraction", "tourism.attraction.viewpoint"], ExploreCategory.VIEWPOINT),
        (["tourism.sights.ruines", "tourism"], ExploreCategory.HERITAGE),
        (["religion.place_of_worship.buddhism"], ExploreCategory.TEMPLE),
        (["man_made.bridge"], ExploreCategory.ATTRACTION),
    ],
)
def test_the_most_specific_kind_wins(keys, category):
    assert _category(keys) is category
