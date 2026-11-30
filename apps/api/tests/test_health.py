"""Smoke tests for /health and /readiness."""

from __future__ import annotations

from httpx import AsyncClient

from app.config import get_settings


async def test_health_ok(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["environment"] == "test"
    assert "version" in payload


async def test_readiness_reports_db_status(client: AsyncClient) -> None:
    """Readiness reflects whether DATABASE_URL points to a live Postgres."""
    response = await client.get("/readiness")
    assert response.status_code == 200
    payload = response.json()

    using_placeholder = "test:test@localhost" in get_settings().database_url
    if using_placeholder:
        assert payload["status"] == "degraded"
        assert payload["database"] == "down"
    else:
        assert payload["status"] == "ready"
        assert payload["database"] == "up"


async def test_database_down_answers_503_not_500(client) -> None:  # type: ignore[no-untyped-def]
    """No reachable Postgres → a clear, retryable 503 (was a bare 500)."""
    from unittest.mock import patch

    from sqlalchemy.exc import OperationalError

    def _boom() -> None:
        raise OperationalError("select 1", {}, Exception("connection refused"))

    with patch("app.routes.jobs.sync_session_scope", side_effect=_boom):
        response = await client.get("/api/jobs/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 503
    assert "Database unavailable" in response.json()["detail"]


async def test_write_routes_are_rate_limited(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The limiter used to be created but never wired: nothing was limited."""
    from app.config import get_settings

    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    from uuid import uuid4

    from app.rate_limit import limiter

    limiter.reset()
    try:
        codes = [
            (await client.delete(f"/api/jobs/{uuid4()}")).status_code for _ in range(3)
        ]
    finally:
        get_settings.cache_clear()
        limiter.reset()
    assert codes[-1] == 429, codes
