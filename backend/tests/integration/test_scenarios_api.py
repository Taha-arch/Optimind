"""Scenario API tests for isolated, persisted what-if runs."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.models.optimization import OptimizationRun


@pytest.fixture()
def api_client(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'scenarios.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def override_get_db():
        session: Session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app, raise_server_exceptions=False), factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _optimization_run(
    run_code: str,
    name: str,
    *,
    scenario_id: int | None = None,
    total_cost: float = 100.0,
    service_level: float = 95.0,
) -> OptimizationRun:
    return OptimizationRun(
        run_code=run_code,
        name=name,
        scenario_id=scenario_id,
        status="OPTIMAL",
        solver_name="test",
        solve_time_seconds=0.1,
        horizon_days=7,
        purchasing_budget=1000,
        objective_value=total_cost,
        objective_weights={"cost_weight": 1, "service_weight": 1, "waste_weight": 1},
        constraints_config={
            "enforce_warehouse_capacity": True,
            "enforce_storage_conditions": True,
            "enforce_expiration": True,
            "enforce_order_deadlines": True,
            "allow_overtime": True,
        },
        cost_breakdown={"total_cost": total_cost},
        kpis={"service_level_pct": service_level},
        baseline_cost_breakdown={},
        baseline_kpis={},
        production_plan=[],
        procurement_plan=[],
        inventory_trajectory=[],
        order_allocations=[],
        line_utilization=[],
        infeasibility_reasons=[],
        validation_report={"is_valid": True, "violations": []},
        is_simulated=True,
    )


def test_scenario_creation_persists_comparison_without_changing_baseline(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = api_client
    with factory() as db:
        baseline = _optimization_run("BASE-1", "Baseline")
        db.add(baseline)
        db.commit()
        baseline_id = baseline.id

    def fake_execute(db, request, overrides):
        assert overrides["budget_multiplier"] == 0.8
        scenario_run = _optimization_run(
            "SCENARIO-1",
            request.name,
            scenario_id=request.scenario_id,
            total_cost=120,
            service_level=90,
        )
        db.add(scenario_run)
        db.commit()
        db.refresh(scenario_run)
        return scenario_run

    monkeypatch.setattr(
        "app.services.scenario_service.execute_optimization_run",
        fake_execute,
    )
    response = client.post(
        "/api/v1/scenarios",
        json={
            "name": "Budget reduction",
            "description": "Reduce available spend by 20 percent.",
            "baseline_run_id": baseline_id,
            "overrides": {"budget_multiplier": 0.8},
        },
    )

    assert response.status_code == 201
    scenario = response.json()
    assert scenario["status"] == "COMPLETED"
    assert scenario["scenario_run_id"] is not None
    assert scenario["comparison"]["total_cost_delta"] == 20
    assert scenario["comparison"]["service_level_delta_pct"] == -5
    assert scenario["overrides"]["budget_multiplier"] == 0.8

    listed = client.get("/api/v1/scenarios")
    fetched = client.get(f"/api/v1/scenarios/{scenario['id']}")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert fetched.status_code == 200

    with factory() as db:
        unchanged_baseline = db.get(OptimizationRun, baseline_id)
        assert unchanged_baseline is not None
        assert unchanged_baseline.scenario_id is None
        assert unchanged_baseline.kpis == {"service_level_pct": 95.0}


def test_scenario_requires_existing_validated_baseline(api_client) -> None:
    client, factory = api_client
    with factory() as db:
        invalid_baseline = _optimization_run("INFEASIBLE-1", "Invalid baseline")
        invalid_baseline.status = "INFEASIBLE"
        invalid_baseline.validation_report = {
            "is_valid": False,
            "violations": ["test"],
        }
        db.add(invalid_baseline)
        db.commit()
        invalid_baseline_id = invalid_baseline.id

    missing = client.post(
        "/api/v1/scenarios",
        json={
            "name": "No baseline",
            "baseline_run_id": 88,
            "overrides": {"demand_multiplier": 1.2},
        },
    )
    empty_override = client.post(
        "/api/v1/scenarios",
        json={
            "name": "No change",
            "baseline_run_id": 88,
            "overrides": {},
        },
    )
    invalid = client.post(
        "/api/v1/scenarios",
        json={
            "name": "Invalid baseline",
            "baseline_run_id": invalid_baseline_id,
            "overrides": {"demand_multiplier": 1.2},
        },
    )

    assert missing.status_code == 404
    assert empty_override.status_code == 422
    assert invalid.status_code == 409


def test_scenario_reoptimizes_without_mutating_the_baseline(api_client) -> None:
    client, _factory = api_client
    imported = client.post("/api/v1/data/import/synthetic")
    assert imported.status_code == 200

    baseline_response = client.post(
        "/api/v1/optimization/run",
        json={"name": "Scenario integration baseline"},
    )
    assert baseline_response.status_code == 200
    baseline = baseline_response.json()

    scenario_response = client.post(
        "/api/v1/scenarios",
        json={
            "name": "Budget reduction scenario",
            "baseline_run_id": baseline["id"],
            "overrides": {"budget_multiplier": 0.8},
        },
    )

    assert scenario_response.status_code == 201
    scenario = scenario_response.json()
    assert scenario["status"] == "COMPLETED"
    assert scenario["comparison"]["baseline_run_code"] == baseline["run_code"]

    scenario_run_response = client.get(
        f"/api/v1/optimization/runs/{scenario['scenario_run_id']}"
    )
    unchanged_baseline_response = client.get(
        f"/api/v1/optimization/runs/{baseline['id']}"
    )
    assert scenario_run_response.status_code == 200
    assert scenario_run_response.json()["scenario_id"] == scenario["id"]
    assert unchanged_baseline_response.json()["kpis"] == baseline["kpis"]
    assert unchanged_baseline_response.json()["cost_breakdown"] == baseline["cost_breakdown"]


def test_scenario_failure_is_persisted_and_returned(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = api_client
    with factory() as db:
        baseline = _optimization_run("BASE-FAILURE-TEST", "Baseline")
        db.add(baseline)
        db.commit()
        baseline_id = baseline.id

    def fail_optimization(*_args, **_kwargs):
        raise RuntimeError("solver service unavailable")

    monkeypatch.setattr(
        "app.services.scenario_service.execute_optimization_run",
        fail_optimization,
    )
    response = client.post(
        "/api/v1/scenarios",
        json={
            "name": "Failed scenario",
            "baseline_run_id": baseline_id,
            "overrides": {"demand_multiplier": 1.2},
        },
    )

    assert response.status_code == 500
    failed = client.get("/api/v1/scenarios")
    assert failed.status_code == 200
    assert failed.json()[0]["status"] == "FAILED"
    assert failed.json()[0]["failure_reason"] == "solver service unavailable"
