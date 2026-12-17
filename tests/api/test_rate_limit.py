"""
Module: test_rate_limit.py

Description:
    Limits as a client sees them, through real endpoints of a test app.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

import httpx
import pytest
from fastapi import Depends

from app.core import ratelimit
from app.core.errors import ConflictError
from app.core.ratelimit import Group, client_ip, rate_limit
from app.main import create_app


@pytest.fixture
def settings(settings):
    return settings.model_copy(
        update={
            "rate_limit_routes_per_minute": 2,
            "rate_limit_routes_per_day": 3,
            "rate_limit_autocomplete_per_day": 3,
            "rate_limit_place_details_per_day": 3,
            "rate_limit_discover_per_minute": 3,
            "rate_limit_discover_anonymous_per_minute": 1,
            "rate_limit_global_per_minute": 5,
        }
    )


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Freeze time at the start of a minute, 60 s before it ends."""
    state = {"now": 1_800_000_000.0}
    monkeypatch.setattr("upstash_ratelimit.limiter.now_ms", lambda: int(state["now"] * 1000))
    monkeypatch.setattr(ratelimit.time, "time", lambda: state["now"])
    return state


@pytest.fixture(autouse=True)
def limited(app):
    for group in set(Group) - {Group.WRITES}:

        @app.get(f"/limited/{group}", dependencies=[Depends(rate_limit(group))])
        async def endpoint() -> str:
            return "ok"

    @app.get("/limited-conflict", dependencies=[Depends(rate_limit(Group.DISCOVER))])
    async def conflict() -> None:
        raise ConflictError("x")


@pytest.fixture
def user(signer):
    def headers() -> dict[str, str]:
        return {"Authorization": f"Bearer {signer.token(sub=str(uuid.uuid4()))}"}

    return headers


async def test_allowed_request_reports_the_tightest_window(client, user):
    response = await client.get("/limited/routes", headers=user())
    assert response.status_code == 200
    assert response.headers["RateLimit-Limit"] == "2"
    assert response.headers["RateLimit-Remaining"] == "1"
    assert response.headers["RateLimit-Reset"] == "60"


async def test_exceeding_the_minute_limit_gets_429(client, user):
    me = user()
    for _ in range(2):
        assert (await client.get("/limited/routes", headers=me)).status_code == 200
    response = await client.get("/limited/routes", headers=me)
    assert response.status_code == 429
    assert response.json()["type"] == "rate_limited"
    assert response.headers["Retry-After"] == "60"
    assert response.headers["RateLimit-Remaining"] == "0"
    assert (await client.get("/limited/routes", headers=user())).status_code == 200


@pytest.mark.parametrize("group", [Group.ROUTES, Group.AUTOCOMPLETE, Group.PLACE_DETAILS])
async def test_limit_resets_but_the_daily_cap_remains(client, user, clock, group):
    me = user()
    for _ in range(2):
        await client.get(f"/limited/{group}", headers=me)
    clock["now"] += 120
    third = await client.get(f"/limited/{group}", headers=me)
    assert (third.status_code, third.headers["RateLimit-Remaining"]) == (200, "0")
    clock["now"] += 120
    fourth = await client.get(f"/limited/{group}", headers=me)
    assert fourth.status_code == 429
    assert int(fourth.headers["Retry-After"]) > 3600
    assert (await client.get(f"/limited/{group}", headers=user())).status_code == 200


async def test_anonymous_callers_are_limited_by_address_and_lower(client, user):
    assert (await client.get("/limited/discover")).status_code == 200
    assert (await client.get("/limited/discover")).status_code == 429
    assert (await client.get("/limited/discover", headers=user())).status_code == 200


async def test_routes_require_sign_in(client):
    assert (await client.get("/limited/routes")).status_code == 401


async def test_blocked_caller_does_not_use_the_global_budget(client, user):
    for _ in range(10):
        await client.get("/limited/discover")
    for _ in range(4):
        assert (await client.get("/limited/default", headers=user())).status_code == 200
    response = await client.get("/limited/default", headers=user())
    assert response.status_code == 429
    assert response.headers["RateLimit-Limit"] == "5"


async def test_headers_are_present_on_errors_too(client):
    response = await client.get("/limited-conflict")
    assert response.status_code == 409
    assert response.headers["RateLimit-Limit"] == "1"


async def test_redis_outage_stops_paid_calls_only(client, user, redis):
    redis.error = httpx.ConnectError("down")
    paid = await client.get("/limited/routes", headers=user())
    assert (paid.status_code, paid.json()["type"]) == (503, "rate_limiter_unavailable")
    assert paid.headers["Retry-After"] == "10"
    free = await client.get("/limited/discover")
    assert free.status_code == 200
    assert "RateLimit-Limit" not in free.headers


async def test_failing_open_is_logged(client, redis, caplog):
    redis.error = httpx.ConnectError("down")
    await client.get("/limited/discover")
    events = [record.msg for record in caplog.records if isinstance(record.msg, dict)]
    event = next(item for item in events if item["event"] == "rate_limit.unavailable")
    assert (event["group"], event["fail_closed"]) == ("discover", False)


@pytest.mark.parametrize(
    ("peer", "header", "on_vercel", "expected"),
    [
        ("10.0.0.1", "203.0.113.7", False, "10.0.0.1"),
        ("10.0.0.1", "203.0.113.7", True, "203.0.113.7"),
        ("10.0.0.1", "203.0.113.7, 10.1.1.1", True, "203.0.113.7"),
        ("10.0.0.1", "", True, "10.0.0.1"),
        ("10.0.0.1", "garbage", True, "unknown"),
        ("2001:db8:1:2:aaaa::1", "", False, "2001:db8:1:2::"),
    ],
)
def test_client_address(settings, peer, header, on_vercel, expected):
    from starlette.requests import Request

    scope = {
        "type": "http",
        "app": create_app(settings),
        "client": (peer, 1),
        "headers": [(b"x-vercel-forwarded-for", header.encode())],
    }
    assert client_ip(Request(scope), behind_vercel=on_vercel) == expected
