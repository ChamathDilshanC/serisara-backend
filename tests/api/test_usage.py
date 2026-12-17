"""
Module: test_usage.py

Description:
    Usage recording is complete and never delays or breaks a response.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import pytest

from app.api.deps import UsageDep
from app.core.errors import ProviderError, ServiceUnavailableError
from app.services import usage


@pytest.fixture
def written(app, monkeypatch):
    rows = []

    async def insert(_, user_id, endpoint, events):
        rows.append((user_id, endpoint, list(events)))

    monkeypatch.setattr(usage, "insert_usage", insert)

    @app.get("/billed")
    async def billed(recorder: UsageDep, fail: bool = False, calls: int = 2) -> str:
        for _ in range(calls):
            recorder.record("sku", 3)
        if fail:
            raise ProviderError("x")
        return "ok"

    return rows


async def test_calls_are_written_in_one_batch(client, written, auth):
    await client.get("/billed", headers=auth.headers)
    assert written == [(auth.user_id, "billed", [("sku", 3), ("sku", 3)])]


async def test_billed_call_is_kept_when_the_request_fails_later(client, written, auth):
    assert (await client.get("/billed?fail=true", headers=auth.headers)).status_code == 502
    assert len(written) == 1


async def test_nothing_is_written_without_billable_calls(client, written, auth):
    await client.get("/billed?calls=0", headers=auth.headers)
    assert written == []


async def test_write_failure_is_logged_but_not_visible(client, written, auth, db, caplog):
    db.error = ServiceUnavailableError("down")
    assert (await client.get("/billed", headers=auth.headers)).status_code == 200
    assert any(
        isinstance(record.msg, dict) and record.msg["event"] == "usage.write_failed"
        for record in caplog.records
    )


async def test_response_is_sent_before_the_write(app, written, auth, monkeypatch):
    order = []

    async def insert(*_):
        order.append("write")

    monkeypatch.setattr(usage, "insert_usage", insert)

    async def send(message):
        if message["type"] == "http.response.body" and not message.get("more_body"):
            order.append("response")

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/billed",
        "raw_path": b"/billed",
        "root_path": "",
        "scheme": "http",
        "query_string": b"",
        "headers": [(b"authorization", auth.headers["Authorization"].encode())],
        "client": ("127.0.0.1", 1),
        "server": ("api.test", 80),
    }
    await app(scope, receive, send)
    assert order == ["response", "write"]
