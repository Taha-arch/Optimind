"""Stage 1 health endpoint and configuration tests."""

from fastapi.testclient import TestClient

from app.api.health import DependencyHealth
from app.main import app


def test_health_endpoint_structure(monkeypatch) -> None:
    """Verify health endpoint returns valid schema with simulated_mode enabled."""
    monkeypatch.setattr("app.api.health.check_db_connection", lambda: (True, "connected"))
    monkeypatch.setattr(
        "app.api.health.check_redis_connection",
        lambda _: DependencyHealth(status="up", detail="connected"),
    )

    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "KPH OptiMind"
    assert payload["simulated_mode"] is True
    assert payload["database"]["status"] == "up"
    assert payload["redis"]["status"] == "up"


def test_health_endpoint_degraded_when_dependency_down(monkeypatch) -> None:
    """Verify health reports degraded cleanly when DB or Redis is unreachable."""
    monkeypatch.setattr(
        "app.api.health.check_db_connection", lambda: (False, "connection refused")
    )
    monkeypatch.setattr(
        "app.api.health.check_redis_connection",
        lambda _: DependencyHealth(status="down", detail="connection refused"),
    )

    client = TestClient(app)
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"]["status"] == "down"
    assert payload["redis"]["status"] == "down"
