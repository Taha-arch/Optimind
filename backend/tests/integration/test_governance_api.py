"""Approval authorization, state transitions, and audit-log integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import app
from app.models.optimization import OptimizationRun


@pytest.fixture()
def api_client(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'governance.db'}",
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
        get_settings.cache_clear()


def _validated_run() -> OptimizationRun:
    return OptimizationRun(
        run_code="GOV-BASE-1",
        name="Governance baseline",
        status="OPTIMAL",
        solver_name="test",
        solve_time_seconds=0.1,
        horizon_days=7,
        purchasing_budget=1000,
        objective_value=100,
        objective_weights={"cost_weight": 1, "service_weight": 1, "waste_weight": 1},
        constraints_config={
            "enforce_warehouse_capacity": True,
            "enforce_storage_conditions": True,
            "enforce_expiration": True,
            "enforce_order_deadlines": True,
            "allow_overtime": True,
        },
        cost_breakdown={"total_cost": 100},
        kpis={"service_level_pct": 95},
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


def test_approval_decisions_need_configured_valid_approver_and_are_audited(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = api_client
    monkeypatch.setenv("GOVERNANCE_APPROVER_TOKEN", "test-approver-token-" + "x" * 40)
    monkeypatch.setenv("GOVERNANCE_APPROVER_ID", "qa-manager")
    get_settings.cache_clear()

    with factory() as db:
        run = _validated_run()
        db.add(run)
        db.commit()
        run_id = run.id

    requested = client.post(
        "/api/v1/governance/approvals",
        json={
            "optimization_run_id": run_id,
            "requested_by": "planner",
            "request_reason": "Review the validated simulated production plan.",
        },
    )
    assert requested.status_code == 201
    approval_id = requested.json()["id"]
    assert requested.json()["status"] == "PENDING"

    wrong_token = client.post(
        f"/api/v1/governance/approvals/{approval_id}/decision",
        headers={"Authorization": "Bearer incorrect"},
        json={"decision": "APPROVED", "reason": "Reviewed."},
    )
    assert wrong_token.status_code == 401

    decided = client.post(
        f"/api/v1/governance/approvals/{approval_id}/decision",
        headers={"Authorization": "Bearer " + "test-approver-token-" + "x" * 40},
        json={"decision": "APPROVED", "reason": "Reviewed validated simulated results."},
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "APPROVED"
    assert decided.json()["decision_by"] == "qa-manager"
    assert decided.json()["is_simulated"] is True

    repeated = client.post(
        f"/api/v1/governance/approvals/{approval_id}/decision",
        headers={"Authorization": "Bearer " + "test-approver-token-" + "x" * 40},
        json={"decision": "REJECTED", "reason": "Cannot change a completed decision."},
    )
    assert repeated.status_code == 409

    headers = {"Authorization": "Bearer " + "test-approver-token-" + "x" * 40}
    approvals = client.get("/api/v1/governance/approvals", headers=headers)
    audit = client.get("/api/v1/governance/audit", headers=headers)
    traces = client.get("/api/v1/governance/traces", headers=headers)
    assert approvals.status_code == 200
    assert audit.status_code == 200
    assert traces.status_code == 200
    assert [event["event_type"] for event in audit.json()] == [
        "APPROVAL_APPROVED",
        "APPROVAL_REQUESTED",
    ]
    assert all(event["is_simulated"] for event in audit.json())


def test_approval_decisions_are_disabled_without_a_strong_configured_token(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _factory = api_client
    monkeypatch.setenv("GOVERNANCE_APPROVER_TOKEN", "too-short")
    get_settings.cache_clear()

    status = client.get("/api/v1/governance/status")
    decision = client.post(
        "/api/v1/governance/approvals/1/decision",
        headers={"Authorization": "Bearer too-short"},
        json={"decision": "REJECTED", "reason": "Review complete."},
    )

    assert status.status_code == 200
    assert status.json()["approvals_enabled"] is False
    assert decision.status_code == 503
    assert client.get("/api/v1/governance/approvals").status_code == 503


def test_approval_flow_is_disabled_outside_simulated_mode(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _factory = api_client
    monkeypatch.setenv("GOVERNANCE_APPROVER_TOKEN", "test-approver-token-" + "x" * 40)
    monkeypatch.setenv("SIMULATED_MODE", "false")
    get_settings.cache_clear()

    status = client.get("/api/v1/governance/status")
    decision = client.post(
        "/api/v1/governance/approvals/1/decision",
        headers={"Authorization": "Bearer " + "test-approver-token-" + "x" * 40},
        json={"decision": "REJECTED", "reason": "Review complete."},
    )

    assert status.status_code == 200
    assert status.json()["approvals_enabled"] is False
    assert decision.status_code == 503


def test_only_validated_simulated_runs_can_be_submitted(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = api_client
    monkeypatch.setenv("GOVERNANCE_APPROVER_TOKEN", "test-approver-token-" + "x" * 40)
    get_settings.cache_clear()
    with factory() as db:
        run = _validated_run()
        run.status = "INFEASIBLE"
        run.validation_report = {"is_valid": False, "violations": ["infeasible"]}
        db.add(run)
        db.commit()
        run_id = run.id

    response = client.post(
        "/api/v1/governance/approvals",
        json={
            "optimization_run_id": run_id,
            "request_reason": "Review this plan.",
        },
    )

    assert response.status_code == 409
