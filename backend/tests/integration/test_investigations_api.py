from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.api.governance import require_approver
from app.models.investigation import Investigation
from app.models.optimization import OptimizationRun
from app.models.scenario import Scenario
from app.schemas.investigation import InvestigationToolInput


@pytest.fixture()
def investigation_client(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'investigations.db'}",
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


def _solver_run(
    db: Session,
    name: str,
    run_number: int,
    *,
    scenario_id: int | None = None,
    total_cost: float = 100.0,
    service_level: float = 95.0,
) -> OptimizationRun:
    record = OptimizationRun(
        run_code=f"INV-{run_number}",
        name=name,
        scenario_id=scenario_id,
        status="OPTIMAL",
        solver_name="test-solver",
        solve_time_seconds=0.01,
        horizon_days=7,
        purchasing_budget=10000,
        objective_value=total_cost,
        objective_weights={"cost_weight": 1, "service_weight": 1, "waste_weight": 1},
        constraints_config={},
        cost_breakdown={"total_cost": total_cost},
        kpis={
            "service_level_pct": service_level,
            "unfulfilled_units": 100 - service_level,
        },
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
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def _install_fake_or_and_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    counter = {"run": 0}

    def fake_run_optimization(db: Session, args):
        counter["run"] += 1
        strategy = args.request.name.rsplit("·", 1)[-1].strip()
        cost = {"baseline": 100.0, "cost_priority": 80.0, "service_priority": 120.0}.get(
            strategy, 110.0
        )
        service = 99.0 if strategy == "service_priority" else 95.0
        return _solver_run(
            db,
            args.request.name,
            counter["run"],
            total_cost=cost,
            service_level=service,
        )

    def fake_create_scenario(db: Session, request):
        assert request.overrides.budget_multiplier == 1.1
        baseline = db.get(OptimizationRun, request.baseline_run_id)
        assert baseline is not None
        run = _solver_run(
            db,
            "Investigation budget sensitivity",
            99,
            total_cost=110.0,
            service_level=97.0,
        )
        scenario = Scenario(
            name=request.name,
            description=request.description,
            baseline_run_id=baseline.id,
            scenario_run_id=run.id,
            status="COMPLETED",
            overrides=request.overrides.model_dump(),
            comparison={
                "baseline_run_code": baseline.run_code,
                "scenario_run_code": run.run_code,
                "baseline_status": baseline.status,
                "scenario_status": run.status,
                "baseline_total_cost": 100.0,
                "scenario_total_cost": 110.0,
                "total_cost_delta": 10.0,
                "baseline_service_level_pct": 95.0,
                "scenario_service_level_pct": 97.0,
                "service_level_delta_pct": 2.0,
            },
            is_simulated=True,
        )
        db.add(scenario)
        db.commit()
        db.refresh(scenario)
        return scenario

    monkeypatch.setattr("app.agents.investigation.run_optimization", fake_run_optimization)
    monkeypatch.setattr("app.agents.investigation.create_scenario", fake_create_scenario)
    monkeypatch.setattr(
        "app.agents.investigation.retrieve_operational_documents",
        lambda _request: {
            "results": [
                {
                    "document_id": "PROC-1",
                    "doc_family": "procurement-policy",
                    "filename": "procurement-v1.txt",
                    "doc_type": "POLICY",
                    "domain": "procurement",
                    "version": "1.0",
                    "page_or_section": "Section 2",
                    "source": "synthetic://procurement-v1",
                    "score": 0.91,
                    "text": "Procurement policies require human review.",
                },
                {
                    "document_id": "PROC-2",
                    "doc_family": "procurement-policy",
                    "filename": "procurement-v2.txt",
                    "doc_type": "POLICY",
                    "domain": "procurement",
                    "version": "2.0",
                    "page_or_section": "Section 2",
                    "source": "synthetic://procurement-v2",
                    "score": 0.88,
                    "text": "Updated procurement policies require human review.",
                },
            ],
            "version_conflicts": [
                {"message": "Conflicting versions found for procurement-policy."}
            ],
            "warnings": ["Conflicting versions found for procurement-policy."],
            "is_grounded": True,
        },
    )


def test_complete_investigation_persists_evidence_experiments_and_review(
    investigation_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = investigation_client
    imported = client.post("/api/v1/data/import/synthetic")
    assert imported.status_code == 200
    _install_fake_or_and_documents(monkeypatch)

    def llm_unavailable(*_args):
        raise httpx.ConnectError("local Ollama unavailable")

    monkeypatch.setattr("app.agents.investigation.generate_grounded_answer", llm_unavailable)
    response = client.post(
        "/api/v1/investigations",
        json={
            "user_request": (
                "Why are we at risk of missing customer deliveries next week, "
                "and what is the cheapest recovery strategy if the purchasing budget "
                "increases by 10%?"
            ),
            "horizon_days": 7,
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "COMPLETED"
    assert body["llm_status"] == "UNAVAILABLE", body
    assert body["approval_status"] == "PENDING_REVIEW"
    assert body["identified_domains"]
    assert len(body["retrieved_documents"]) == 2
    assert any("Conflicting versions" in warning for warning in body["warnings"])
    assert {item["strategy"] for item in body["optimization_experiments"]} == {
        "baseline",
        "cost_priority",
        "service_priority",
        "user_assumption_sensitivity",
    }
    assert body["recommended_decisions"][0]["strategy"] == "cost_priority"
    assert body["recommended_decisions"][0]["expected_impact"]["total_cost"] == 80
    assert {tool["tool_name"] for tool in body["tool_executions"]} >= {
        "get_operational_kpis",
        "get_inventory_status",
        "get_supplier_information",
        "analyze_demand",
        "retrieve_operational_documents",
        "run_optimization",
        "validate_solution",
        "create_scenario",
        "compare_scenarios",
    }
    assert "Local LLM unavailable" in " ".join(body["warnings"])

    detail = client.get(f"/api/v1/investigations/{body['id']}")
    listed = client.get("/api/v1/investigations")
    assert detail.status_code == 200
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    app.dependency_overrides[require_approver] = lambda: "test-approver"
    approved = client.patch(
        f"/api/v1/investigations/{body['id']}/review",
        json={"approval_status": "APPROVED", "note": "Validated for simulated review."},
    )
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "APPROVED"
    assert approved.json()["approval_note"] == "Validated for simulated review."
    assert approved.json()["reviewed_by"] == "test-approver"
    assert approved.json()["reviewed_at"] is not None

    with factory() as db:
        persisted = db.get(Investigation, body["id"])
        assert persisted is not None
        assert persisted.completed_at is not None
        assert db.query(OptimizationRun).count() == 4
        assert db.query(Scenario).count() == 1


def test_missing_operational_data_is_partial_and_does_not_run_solver(
    investigation_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _factory = investigation_client
    monkeypatch.setattr(
        "app.agents.investigation.retrieve_operational_documents",
        lambda _request: {
            "results": [],
            "version_conflicts": [],
            "warnings": ["No relevant documents."],
            "is_grounded": False,
        },
    )
    monkeypatch.setattr(
        "app.agents.investigation.generate_grounded_answer",
        lambda *_args: "No operational dataset is loaded.",
    )
    monkeypatch.setattr(
        "app.agents.investigation.run_optimization",
        lambda *_args: pytest.fail("No solver run is allowed without a recorded budget."),
    )
    response = client.post(
        "/api/v1/investigations",
        json={"user_request": "What is happening in inventory?", "horizon_days": 7},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "PARTIAL"
    assert body["optimization_experiments"] == []
    assert body["root_causes"][0]["cause"] == "Operational data is unavailable"
    assert body["recommended_decisions"], body


def test_solver_failure_is_recorded_without_invented_results(
    investigation_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _factory = investigation_client
    assert client.post("/api/v1/data/import/synthetic").status_code == 200
    _install_fake_or_and_documents(monkeypatch)

    def fail_solver(*_args):
        raise RuntimeError("solver service unavailable")

    monkeypatch.setattr("app.agents.investigation.run_optimization", fail_solver)
    monkeypatch.setattr(
        "app.agents.investigation.create_scenario",
        lambda *_args: pytest.fail("A failed baseline must not produce a scenario."),
    )
    monkeypatch.setattr(
        "app.agents.investigation.generate_grounded_answer",
        lambda *_args: "No validated solver alternatives are available.",
    )
    response = client.post(
        "/api/v1/investigations",
        json={"user_request": "Find the cheapest recovery strategy for deliveries", "horizon_days": 7},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "PARTIAL"
    assert all(item["status"] == "FAILED" for item in body["optimization_experiments"])
    assert all("total_cost" not in item for item in body["optimization_experiments"])
    assert any(item["error"] == "solver service unavailable" for item in body["optimization_experiments"])


def test_investigation_invokes_real_or_engine_for_strategy_comparison(
    investigation_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = investigation_client
    assert client.post("/api/v1/data/import/synthetic").status_code == 200
    monkeypatch.setattr(
        "app.agents.investigation.retrieve_operational_documents",
        lambda _request: {
            "results": [],
            "version_conflicts": [],
            "warnings": ["No relevant documents."],
            "is_grounded": False,
        },
    )
    monkeypatch.setattr(
        "app.agents.investigation.generate_grounded_answer",
        lambda *_args: "Recommendation is based on persisted solver results.",
    )
    response = client.post(
        "/api/v1/investigations",
        json={
            "user_request": "Find the cheapest validated recovery strategy for customer deliveries.",
            "horizon_days": 7,
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] in {"COMPLETED", "PARTIAL"}
    solver_tools = [
        tool for tool in body["tool_executions"]
        if tool["tool_name"] == "run_optimization"
    ]
    assert len(solver_tools) == 3
    assert all(tool["status"] == "COMPLETED" for tool in solver_tools)
    assert all(tool["output"]["run_code"] for tool in solver_tools)
    with factory() as db:
        assert db.query(OptimizationRun).count() == 3
        assert all(
            run.validation_report
            for run in db.query(OptimizationRun).all()
        )


def test_invalid_tool_arguments_and_api_requests_are_rejected(investigation_client) -> None:
    client, factory = investigation_client
    with pytest.raises(ValueError):
        InvestigationToolInput(horizon_days=31)
    invalid_horizon = client.post(
        "/api/v1/investigations",
        json={"user_request": "Investigate current inventory", "horizon_days": 31},
    )
    invalid_alert = client.post(
        "/api/v1/investigations",
        json={
            "user_request": "Investigate current inventory",
            "related_alert_ids": [-1],
        },
    )
    assert invalid_horizon.status_code == 422
    assert invalid_alert.status_code == 422
    with factory() as db:
        assert db.query(Investigation).count() == 0
