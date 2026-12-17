"""
Module: conftest.py

Description:
    Shared fixtures. Placeholder environment variables are set before the
    application is imported, because the app reads its settings at import time.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import io
import json
import os
import urllib.error
import uuid

_ENV = {
    "ENV": "test",
    "SUPABASE_URL": "https://project.supabase.test",
    "SUPABASE_SERVICE_ROLE_KEY": "test-service-role",
    "DATABASE_URL": "postgresql://test:test@127.0.0.1:1/test",
    "GOOGLE_MAPS_SERVER_KEY": "test-google-key",
    "UPSTASH_REDIS_REST_URL": "https://redis.test",
    "UPSTASH_REDIS_REST_TOKEN": "test-redis-token",
}
os.environ.update(_ENV)

from collections.abc import AsyncIterator  # noqa: E402

import httpx  # noqa: E402
import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402

from app.api.resources import build_resources, publish_resources  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.fakes import FakeDatabase, FakeRedis  # noqa: E402
from tests.tokens import Signer  # noqa: E402


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None)


@pytest.fixture
def redis() -> FakeRedis:
    return FakeRedis()


@pytest.fixture
def db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
async def app(settings: Settings, redis: FakeRedis, db: FakeDatabase) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    async with httpx.AsyncClient() as http:
        publish_resources(application, build_resources(settings, http, redis, db))
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as http:
        yield http


class FakeKeyEndpoint:
    """Stands in for the Supabase JWKS endpoint."""

    def __init__(self, signer: Signer) -> None:
        self.signers = [signer]
        self.fetches = 0
        self.down = False


@pytest.fixture
def signer() -> Signer:
    return Signer()


@pytest.fixture(autouse=True)
def jwks(monkeypatch, signer: Signer) -> FakeKeyEndpoint:
    """Replace only the network read of PyJWKClient; its caching logic stays real."""
    endpoint = FakeKeyEndpoint(signer)

    class Opener:
        def open(self, request, timeout):
            endpoint.fetches += 1
            if endpoint.down:
                raise urllib.error.URLError("down")
            return io.BytesIO(json.dumps({"keys": [s.jwk for s in endpoint.signers]}).encode())

    client = jwt.jwks_client
    real = client.urllib.request.build_opener

    def build_opener(*handlers):
        is_jwks = any(isinstance(item, client._NoRedirectHandler) for item in handlers)
        return Opener() if is_jwks else real(*handlers)

    monkeypatch.setattr(client.urllib.request, "build_opener", build_opener)
    return endpoint


class SignedIn:
    """A signed-in caller for API tests."""

    def __init__(self, signer: Signer) -> None:
        self.user_id = uuid.uuid4()
        self.headers = {"Authorization": f"Bearer {signer.token(sub=str(self.user_id))}"}


@pytest.fixture
def auth(signer: Signer) -> SignedIn:
    return SignedIn(signer)
