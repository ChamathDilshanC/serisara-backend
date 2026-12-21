"""
Module: test_landing.py

Description:
    The page at the root of the service, and who may read the API documentation.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import base64
import hashlib
import re

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app


def _client(monkeypatch, **variables: str) -> httpx.AsyncClient:
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    transport = httpx.ASGITransport(app=create_app(Settings(_env_file=None)))
    return httpx.AsyncClient(transport=transport, base_url="http://api.test")


async def test_the_page_is_cached_and_needs_no_dependency(client, db, redis):
    db.error = redis.error = OSError("down")
    response = await client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "public, max-age=300, s-maxage=86400"
    assert "set-cookie" not in response.headers
    assert "Upstash Redis" in response.text


async def test_the_policy_allows_only_the_style_and_script_of_the_page(client):
    response = await client.get("/")
    policy = response.headers["content-security-policy"]
    for tag in ("style", "script"):
        (content,) = re.findall(f"<{tag}>(.*?)</{tag}>", response.text, re.DOTALL)
        digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in policy
    assert "unsafe" not in policy
    # Inline styles would be blocked silently.
    assert " style=" not in response.text


async def test_the_page_reveals_no_address_and_no_setting(client, settings):
    text = (await client.get("/")).text
    links = set(re.findall(r'href="(https?://[^/"]+)', text))
    assert links == {
        "https://www.geoapify.com",
        "https://www.openstreetmap.org",
        "https://api.met.no",
        "https://creativecommons.org",
    }
    for name, value in settings:
        assert name.upper() not in text
        # Short values such as "5" or "test" are ordinary text.
        if len(str(value)) > 8:
            assert str(value) not in text


async def test_every_area_of_the_api_is_described(client, app):
    described = {
        tag
        for tags in re.findall(r'data-tags="([^"]+)"', (await client.get("/")).text)
        for tag in tags.split()
    }
    operations = [
        operation for path in app.openapi()["paths"].values() for operation in path.values()
    ]
    assert described == {tag for operation in operations for tag in operation["tags"]}


@pytest.mark.parametrize(
    ("variables", "is_open"),
    [
        ({"ENV": "staging"}, True),
        ({"ENV": "production"}, False),
        ({"ENV": "production", "API_DOCS": "true"}, True),
        ({"ENV": "staging", "API_DOCS": "false"}, False),
    ],
)
async def test_who_may_read_the_documentation(monkeypatch, variables, is_open):
    async with _client(monkeypatch, **variables) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert (await client.get(path)).status_code == (200 if is_open else 404)
        page = (await client.get("/")).text
        assert f"<strong>{variables['ENV']}</strong>" in page
        assert ('href="/docs"' in page) is is_open
