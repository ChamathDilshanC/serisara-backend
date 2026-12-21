"""
Module: test_place_search.py

Description:
    The search in our own places, by their names in all three languages, against the real tables.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import asyncpg
import pytest
import respx

from tests.geoapify import AUTOCOMPLETE_URL

TOOTH_SI = "ශ්\u200dරී දළදා මාළිගාව"


@pytest.fixture(autouse=True)
def geoapify():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(AUTOCOMPLETE_URL).respond(json={"results": []})


@pytest.fixture
def search(api, owner):
    async def call(query, **params):
        response = await api.get(
            "/v1/places/autocomplete", params={"q": query, **params}, headers=owner.headers
        )
        assert response.status_code == 200
        return response.json()["own_places"]

    return call


@pytest.fixture
async def tooth(sandbox):
    return await sandbox.add_place(
        "Temple of the Tooth",
        lat=7.294,
        lng=80.641,
        category="temple",
        name_si=TOOTH_SI,
        name_ta="தலதா மாளிகை",
    )


@pytest.mark.parametrize(
    "query",
    [
        "temple",
        "TOOTH",
        "of the to",
        "ශ්\u200dරී දළදා",
        "ශ්රී දළදා",  # typed without the joiner
        "දළදා",
        "දළදා මාළිගාව",  # without the first word
        "මාළිගා",
        "தலதா",
        "மாளி",
    ],
)
async def test_every_name_is_searched_from_the_start_of_a_word(search, tooth, query):
    assert [place["id"] for place in await search(query)] == [str(tooth)]


@pytest.mark.parametrize("query", ["ooth", "ළදා", "%%", "__", "'; --", "temple x"])
async def test_no_match(search, tooth, query):
    assert await search(query) == []


async def test_names_stored_as_separate_letters_are_found(search, sandbox):
    await sandbox.add_place("Port", name_si="ප\u0ddc\u0dcaට්")
    assert len(await search("ප\u0ddd")) == 1


async def test_an_alias_is_searched_but_not_shown(search, sandbox):
    place = await sandbox.add_place("Ella Rock", name_si="ඇල්ල ගල", aliases=["ඇල්ල රොක්"])
    for query in ("ඇල්ල රොක්", "රොක්", "ඇල්ල ගල"):
        found = await search(query, language="si")
        assert [(item["id"], item["name"]) for item in found] == [(str(place), "ඇල්ල ගල")]


async def test_the_name_follows_the_language_and_falls_back_to_english(search, sandbox, tooth):
    answer = {
        "id": str(tooth),
        "category": "temple",
        "lat": 7.294,
        "lng": 80.641,
        "district": None,
    }
    assert await search("දළදා") == [answer | {"name": "Temple of the Tooth"}]
    assert await search("tooth", language="si") == [answer | {"name": TOOTH_SI}]
    assert (await search("tooth", language="ta"))[0]["name"] == "தலதா மாளிகை"
    await sandbox.add_place("Tooth Rock")
    assert (await search("tooth rock", language="si"))[0]["name"] == "Tooth Rock"


async def test_order_and_limit(search, sandbox):
    await sandbox.add_place("Big Rock", lat=6.9)
    await sandbox.add_place("Rock Far", lat=8.0)
    await sandbox.add_place("Rock Near", lat=6.95)

    async def names(**params):
        return [place["name"] for place in await search("rock", **params)]

    assert await names() == ["Rock Far", "Rock Near", "Big Rock"]
    assert await names(lat=6.9, lng=80.5) == ["Rock Near", "Rock Far", "Big Rock"]
    for number in range(4):
        await sandbox.add_place(f"Rock {number}")
    assert len(await names()) == 5


async def test_drafts_stay_hidden(search, sandbox):
    await sandbox.add_place("Secret Rock", status="draft")
    assert await search("secret") == []


async def test_names_are_never_empty(sandbox, tooth):
    for column in ("name_si", "name_ta"):
        await sandbox.rejects(
            asyncpg.CheckViolationError,
            f"update public.places set {column} = '' where id = $1",  # noqa: S608  # constant
            tooth,
        )


@pytest.mark.parametrize("aliases", ["{null}", "{1,2,3,4,5,6,7,8,9,10,11}"])
async def test_aliases_are_limited(sandbox, tooth, aliases):
    await sandbox.rejects(
        asyncpg.CheckViolationError,
        "update public.places set aliases = $2::text::text[] where id = $1",
        tooth,
        aliases,
    )
