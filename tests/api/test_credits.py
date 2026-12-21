"""
Module: test_credits.py

Description:
    The daily credit budget of the map provider, per user and in total.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import uuid

import httpx
import pytest
import respx

from app.core import ratelimit
from app.services import places, usage
from tests.geoapify import AUTOCOMPLETE_URL, SUGGESTIONS

NOON = 1_800_014_400.0  # 12:00 UTC


@pytest.fixture
def settings(settings):
    return settings.model_copy(
        update={"geoapify_credits_per_user_per_day": 2, "geoapify_credits_per_day": 3}
    )


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOON}
    monkeypatch.setattr("upstash_ratelimit.limiter.now_ms", lambda: int(state["now"] * 1000))
    monkeypatch.setattr(ratelimit.time, "time", lambda: state["now"])

    async def nothing(*_):
        return []

    monkeypatch.setattr(usage, "insert_usage", nothing)
    monkeypatch.setattr(places.queries, "search_places", nothing)
    return state


@pytest.fixture
def search_api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(AUTOCOMPLETE_URL).respond(json=SUGGESTIONS)


@pytest.fixture
def search(client, signer):
    async def call(user, query):
        headers = {"Authorization": f"Bearer {signer.token(sub=user)}"}
        return await client.get(f"/v1/places/autocomplete?q={query}", headers=headers)

    return call


async def test_a_user_has_a_daily_budget(search, search_api, clock):
    me, other = str(uuid.uuid4()), str(uuid.uuid4())
    for query in ("ella", "kandy"):
        assert (await search(me, query)).status_code == 200
    refused = await search(me, "galle")
    assert (refused.status_code, refused.json()["type"]) == (429, "rate_limited")
    # The headers describe the budget, not the limit per minute that still has room.
    assert refused.headers["RateLimit-Limit"] == "2"
    assert refused.headers["RateLimit-Remaining"] == "0"
    assert refused.headers["Retry-After"] == str(12 * 3600)
    assert search_api.call_count == 2
    # What is cached stays available, and a blocked user leaves the shared budget alone.
    assert (await search(me, "ella")).status_code == 200
    assert (await search(other, "galle")).status_code == 200
    clock["now"] += 86_400
    assert (await search(me, "matara")).status_code == 200


async def test_the_budget_of_everyone_is_503(search, search_api):
    for query in ("ella", "kandy", "galle"):
        assert (await search(str(uuid.uuid4()), query)).status_code == 200
    refused = await search(str(uuid.uuid4()), "matara")
    assert (refused.status_code, refused.json()["type"]) == (503, "quota_exhausted")
    assert refused.headers["Retry-After"] == str(12 * 3600)
    assert search_api.call_count == 3


async def test_nothing_is_spent_while_the_budget_cannot_be_checked(search, search_api, redis):
    redis.error = httpx.ConnectError("down")
    refused = await search(str(uuid.uuid4()), "ella")
    assert (refused.status_code, refused.json()["type"]) == (503, "rate_limiter_unavailable")
    assert not search_api.called
