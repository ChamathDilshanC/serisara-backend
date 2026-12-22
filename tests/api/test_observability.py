"""
Module: test_observability.py

Description:
    Error reports, request counters and compression.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-22
"""

import json
import subprocess
import sys

import httpx
import pytest
import respx
import sentry_sdk

from app.core.config import Settings
from app.main import create_app
from app.services import discover, places, usage
from tests.geoapify import AUTOCOMPLETE_URL, SUGGESTIONS

DSN = "https://public@sentry.test/1"


@pytest.fixture
def reports():
    """Collect what would be sent to Sentry, and switch the client off afterwards."""
    envelopes = []
    yield envelopes
    sentry_sdk.init()


def _broken_app(settings, reports):
    app = create_app(settings)
    sentry_sdk.get_client().transport.capture_envelope = reports.append

    @app.get("/broken/{place}")
    async def broken(place: str) -> None:
        raise RuntimeError(f"failed for {place}")

    return app


async def _get(app, path, **kwargs):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as client:
        return await client.get(path, **kwargs)


def _access_log(caplog):
    return next(
        record.msg
        for record in reversed(caplog.records)
        if isinstance(record.msg, dict) and record.msg["event"] == "request.completed"
    )


async def test_unexpected_error_is_reported_without_user_data(reports):
    app = _broken_app(Settings(_env_file=None, sentry_dsn=DSN), reports)
    response = await _get(
        app, "/broken/user-home?lat=6.912345678", headers={"Authorization": "Bearer token-value"}
    )
    assert response.status_code == 500
    (envelope,) = reports
    event = envelope.get_event()
    assert event["environment"] == "test"
    assert event["tags"] == {
        "request_id": response.headers["X-Request-ID"],
        "route": "/broken/{place}",
    }
    assert event["exception"]["values"][0]["type"] == "RuntimeError"
    sent = json.dumps(event, default=str)
    for private in ("user-home", "6.912345678", "token-value"):
        assert private not in sent


@pytest.mark.parametrize("dsn", [None, ""])
async def test_nothing_is_configured_without_a_dsn(dsn, monkeypatch):
    def fail(**_):
        raise AssertionError("Sentry must stay off")

    monkeypatch.setattr(sentry_sdk, "init", fail)
    create_app(Settings(_env_file=None, sentry_dsn=dsn))


def test_sentry_is_not_imported_without_a_dsn():
    code = "import sys, app.main; sys.exit('sentry_sdk' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0  # noqa: S603


async def test_access_log_counts_provider_calls(client, auth, caplog, monkeypatch):
    async def insert(*_):
        return None

    async def search(*_):
        return []

    monkeypatch.setattr(usage, "insert_usage", insert)
    monkeypatch.setattr(places.queries, "search_places", search)
    with respx.mock(assert_all_called=False) as mock:
        mock.get(AUTOCOMPLETE_URL).respond(json=SUGGESTIONS)
        await client.get("/v1/places/autocomplete?q=ella", headers=auth.headers)
    entry = _access_log(caplog)
    assert entry["provider_calls"] == 1
    assert entry["cache_misses"] == 1


async def test_access_log_counts_cache_lookups(client, caplog, monkeypatch):
    async def fetch(*_):
        return []

    monkeypatch.setattr(discover.queries, "fetch_nearby", fetch)
    for name in ("cache_misses", "cache_hits"):
        await client.get("/v1/discover/nearby?lat=6.9&lng=80.5")
        assert _access_log(caplog)[name] == 1


async def test_access_log_counts_rejections(client, auth, caplog, settings):
    for _ in range(settings.rate_limit_writes_per_minute + 1):
        response = await client.post("/v1/trips", headers=auth.headers)
    assert response.status_code == 429
    assert _access_log(caplog)["rate_limited"] == 1


async def test_large_answers_are_compressed(client):
    plain = await client.get("/openapi.json", headers={"Accept-Encoding": "identity"})
    packed = await client.get("/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert "Content-Encoding" not in plain.headers
    assert packed.headers["Content-Encoding"] == "gzip"
    assert int(packed.headers["Content-Length"]) < int(plain.headers["Content-Length"]) / 4
    assert packed.json() == plain.json()


async def test_small_answers_are_not_compressed(client):
    response = await client.get("/v1/health", headers={"Accept-Encoding": "gzip"})
    assert "Content-Encoding" not in response.headers
