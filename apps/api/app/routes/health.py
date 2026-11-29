"""Liveness + readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app import __version__
from app.config import get_settings
from app.db_sync import get_sync_engine
from app.models.api import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Liveness probe — process is up."""
    settings = get_settings()
    return HealthResponse(version=__version__, environment=settings.environment)


@router.get("/readiness", response_model=ReadinessResponse)
def readiness() -> ReadinessResponse:
    """Readiness probe — DB reachable through the engine the app really uses.

    Every route and the worker talk to Postgres through the sync (psycopg)
    engine; this probe used to test the async (asyncpg) one instead.
    """
    try:
        with get_sync_engine().connect() as conn:
            conn.execute(text("select 1"))
    except Exception as exc:
        return ReadinessResponse(
            status="degraded",
            database="down",
            detail=type(exc).__name__,
        )
    return ReadinessResponse(status="ready", database="up")
