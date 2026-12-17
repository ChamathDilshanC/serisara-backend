"""
Module: test_config.py

Description:
    Settings validation.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_missing_required_variable_fails_fast(monkeypatch):
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)


def test_empty_variable_counts_as_missing(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_SERVER_KEY", "")
    with pytest.raises(ValidationError, match="google_maps_server_key"):
        Settings(_env_file=None)


def test_unimplemented_routing_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("ROUTING_PROVIDER", "mapbox")
    with pytest.raises(ValidationError, match="routing_provider"):
        Settings(_env_file=None)


def test_redis_emulator_is_refused_in_production(monkeypatch):
    monkeypatch.setenv("UPSTASH_EMULATOR", "true")
    assert Settings(_env_file=None).upstash_emulator
    monkeypatch.setenv("ENV", "production")
    with pytest.raises(ValidationError, match="local development only"):
        Settings(_env_file=None)


def test_origins_are_split_on_commas(monkeypatch):
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://a.test, https://b.test,")
    assert Settings(_env_file=None).cors_allow_origins == ["https://a.test", "https://b.test"]


def test_secrets_are_not_shown_in_repr(settings):
    assert "test-google-key" not in repr(settings)


def test_supabase_base_url_has_no_trailing_slash(settings):
    assert settings.supabase_base_url == "https://project.supabase.test"
