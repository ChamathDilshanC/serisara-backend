"""
Module: test_resources.py

Description:
    Client lifecycle and database pool behaviour without a server.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import sys

import pytest

from app.api.resources import lifespan, open_resources
from app.core.errors import ServiceUnavailableError
from app.db.pool import Database
from app.main import create_app


async def test_opening_resources_needs_no_network(settings):
    async with open_resources(settings) as resources:
        assert resources.settings is settings
        assert not resources.http.is_closed
    assert resources.http.is_closed


async def test_lifespan_publishes_resources(settings):
    app = create_app(settings)
    async with lifespan(app):
        assert app.state.resources.settings is settings


async def test_unreachable_database_raises_typed_error(settings):
    async with open_resources(settings) as resources:
        with pytest.raises(ServiceUnavailableError) as caught:
            await resources.db.ping()
    assert caught.value.code == "database_unavailable"


async def test_using_an_unopened_pool_is_a_programming_error():
    with pytest.raises(RuntimeError):
        await Database("postgresql://x", max_size=1, timeout_s=1).ping()


async def test_httpcore_finds_sniffio():
    """Without it, every Redis and Geoapify call repeats a slow, failing import."""
    from httpcore._synchronization import current_async_library

    assert current_async_library() == "asyncio"
    assert "sniffio" in sys.modules
