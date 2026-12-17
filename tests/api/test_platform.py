"""
Module: test_platform.py

Description:
    Behaviour every endpoint shares: request IDs, errors, size limit, CORS and
    the OpenAPI document.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import httpx
import pytest
from openapi_spec_validator import validate
from pydantic import BaseModel

from app.core.errors import ConflictError, ProviderQuotaError
from app.main import create_app


class Echo(BaseModel):
    value: int


@pytest.fixture
def probe(app):
    """Add routes that fail in each way the platform must handle."""

    @app.post("/probe")
    async def echo(body: Echo) -> Echo:
        return body

    @app.get("/probe/items/{item_id}")
    async def item(item_id: str) -> str:
        return item_id

    @app.get("/probe/conflict")
    async def conflict() -> None:
        raise ConflictError("Already there.")

    @app.get("/probe/quota")
    async def quota() -> None:
        raise ProviderQuotaError("Come back later.")

    @app.get("/probe/crash")
    async def crash() -> None:
        raise RuntimeError("internal detail")


async def test_request_id_is_generated_and_echoed(client):
    assert len((await client.get("/v1/health")).headers["X-Request-ID"]) == 32
    response = await client.get("/v1/health", headers={"X-Request-ID": "abc-123"})
    assert response.headers["X-Request-ID"] == "abc-123"


async def test_unsafe_request_id_is_replaced(client):
    response = await client.get("/v1/health", headers={"X-Request-ID": "bad id {}"})
    assert response.headers["X-Request-ID"] != "bad id {}"


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/probe/conflict", 409, "conflict"),
        ("/probe/quota", 503, "quota_exhausted"),
        ("/probe/crash", 500, "internal_error"),
        ("/missing", 404, "not_found"),
    ],
)
async def test_errors_are_problem_details(client, probe, path, status, code):
    response = await client.get(path, headers={"X-Request-ID": "r1"})
    body = response.json()
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["X-Request-ID"] == "r1"
    assert (body["type"], body["status"], body["request_id"]) == (code, status, "r1")
    assert "internal detail" not in response.text


async def test_wrong_method_is_problem_details(client):
    response = await client.post("/v1/health")
    assert response.status_code == 405
    assert response.json()["type"] == "method_not_allowed"


async def test_validation_error_names_the_field_but_not_the_value(client, probe):
    response = await client.post("/probe", json={"value": "my-location"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["location"] == "body.value"
    assert "my-location" not in response.text


async def test_declared_oversized_body_is_rejected(client, probe):
    response = await client.post("/probe", content=b"x" * (100 * 1024 + 1))
    assert response.status_code == 413
    assert response.json()["type"] == "payload_too_large"


async def test_chunked_oversized_body_is_rejected(client, probe):
    async def chunks():
        for _ in range(30):
            yield b"x" * 4096

    response = await client.post("/probe", content=chunks())
    assert response.status_code == 413


async def test_body_within_limit_reaches_the_endpoint(client, probe):
    assert (await client.post("/probe", json={"value": 3})).json() == {"value": 3}


@pytest.mark.parametrize(
    ("path", "route"),
    [
        ("/v1/health?lat=6.9271", "/v1/health"),
        ("/probe/items/secret-id", "/probe/items/{item_id}"),
        ("/missing/secret-id", "unmatched"),
    ],
)
async def test_access_log_has_route_template_only(client, probe, caplog, path, route):
    await client.get(path)
    line = caplog.records[-1].msg
    assert (line["event"], line["route"]) == ("request.completed", route)
    assert "6.9271" not in str(line)
    assert "secret-id" not in str(line)


async def test_cors_is_closed_by_default(client):
    response = await client.get("/v1/health", headers={"Origin": "https://evil.test"})
    assert "access-control-allow-origin" not in response.headers


async def test_cors_allows_only_configured_origins(settings):
    app = create_app(settings.model_copy(update={"cors_allow_origins": ["https://admin.test"]}))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as client:
        good = await client.get("/v1/health", headers={"Origin": "https://admin.test"})
        bad = await client.get("/v1/health", headers={"Origin": "https://evil.test"})
    assert good.headers["access-control-allow-origin"] == "https://admin.test"
    assert "access-control-allow-origin" not in bad.headers


def test_openapi_document_is_valid(app):
    validate(app.openapi())
