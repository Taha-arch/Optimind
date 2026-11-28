"""Health-check endpoints reporting application, DB, and Redis status."""

from datetime import datetime, timezone
from typing import Literal

import redis
from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.database import check_db_connection

router = APIRouter(tags=["health"])


class DependencyHealth(BaseModel):
    status: Literal["up", "down"]
    detail: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app_name: str
    environment: str
    simulated_mode: bool
    timestamp_utc: str
    database: DependencyHealth
    redis: DependencyHealth


def check_redis_connection(redis_url: str) -> DependencyHealth:
    """Ping Redis cleanly with a short socket timeout."""
    try:
        client = redis.from_url(redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
        client.ping()
        return DependencyHealth(status="up", detail="connected")
    except Exception as exc:
        return DependencyHealth(status="down", detail=str(exc))


@router.get("/health", response_model=HealthResponse)
@router.get("/api/v1/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Report application, PostgreSQL, and Redis health."""
    settings = get_settings()
    db_ok, db_detail = check_db_connection()
    db_health = DependencyHealth(status="up" if db_ok else "down", detail=db_detail)
    redis_health = check_redis_connection(settings.redis_url)

    overall: Literal["ok", "degraded"] = (
        "ok" if db_health.status == "up" and redis_health.status == "up" else "degraded"
    )

    return HealthResponse(
        status=overall,
        app_name=settings.app_name,
        environment=settings.app_env,
        simulated_mode=settings.simulated_mode,
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        database=db_health,
        redis=redis_health,
    )
