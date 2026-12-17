"""
Module: conftest.py

Description:
    Shared fixtures. Placeholder environment variables are set before the
    application is imported, because the app reads its settings at import time.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import os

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
import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402

from app.api.resources import Resources  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.fakes import FakeDatabase, FakeRedis  # noqa: E402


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
        application.state.resources = Resources(settings=settings, http=http, redis=redis, db=db)
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as http:
        yield http
