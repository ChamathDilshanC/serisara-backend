"""
Module: test_health.py

Description:
    Health endpoints.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from app.api.v1 import health


async def test_liveness_ignores_dependencies(client, db, redis):
    db.error = redis.error = RuntimeError("down")
    response = await client.get("/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_when_dependencies_answer(client):
    response = await client.get("/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


async def test_not_ready_when_database_fails(client, db):
    db.error = OSError("secret host name")
    response = await client.get("/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "error", "redis": "ok"}
    assert "secret" not in response.text


async def test_slow_redis_times_out(client, redis, monkeypatch):
    monkeypatch.setattr(health, "_CHECK_TIMEOUT_S", 0.01)
    redis.delay_s = 1
    response = await client.get("/v1/health/ready")
    assert response.json()["checks"]["redis"] == "error"
