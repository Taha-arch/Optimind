"""Focused tests for the local agent workflow and Ollama integration."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.agents.ollama import _grounding_context, check_ollama
from app.agents.schemas import AgentRequest, AgentResponse
from app.agents.supervisor import run_agent_workflow
from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import app
from app.models.governance import AgentTrace
from app.models.master_data import Product, StorageZone, Supplier, Warehouse
from app.models.optimization import OptimizationRun
from app.models.operations import CustomerOrder, InventoryBatch
from app.models.scenario import Scenario
from app.agents.tools import get_inventory_status


@pytest.fixture()
def db_session(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'agents.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_knowledge_request_returns_citations_and_trace(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.agents.supervisor.retrieve_operational_documents",
        lambda _: {
            "results": [
                {
                    "document_id": "DOC-1",
                    "filename": "storage.txt",
                    "version": "1.0",
                    "page_or_section": "Section 1",
                    "source": "Simulated SOP",
                    "text": "Store refrigerated products between 2 and 8 Celsius.",
                }
            ],
            "warnings": [],
            "is_grounded": True,
        },
    )
    monkeypatch.setattr(
        "app.agents.supervisor.generate_grounded_answer",
        lambda *_: "The simulated SOP specifies 2-8 Celsius.",
    )

    response = run_agent_workflow(
        db_session,
        AgentRequest(query="What temperature does the storage SOP require?"),
    )

    assert response.status == "completed"
    assert response.intent == "knowledge"
    assert response.citations[0].document_id == "DOC-1"
    assert "retrieve_operational_documents" in response.execution_trace[-1]
    trace = db_session.get(AgentTrace, response.trace_id)
    assert trace is not None
    assert trace.user_request == "What temperature does the storage SOP require?"
    assert trace.citations[0]["document_id"] == "DOC-1"


def test_ollama_failure_preserves_structured_result_without_cloud_fallback(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.agents.supervisor.retrieve_operational_documents",
        lambda _: {"results": [], "warnings": [], "is_grounded": False},
    )

    def unavailable(*_args):
        raise httpx.ConnectError("local service unavailable")

    monkeypatch.setattr("app.agents.supervisor.generate_grounded_answer", unavailable)

    response = run_agent_workflow(
        db_session,
        AgentRequest(query="What does the storage SOP say?"),
    )

    assert response.status == "llm_unavailable"
    assert response.tool_result["is_grounded"] is False
    assert "no cloud model" in response.answer


def test_inventory_status_reports_product_stock_and_open_orders(
    db_session: Session,
) -> None:
    product = Product(
        code="PROD-001",
        name="Synthetic product",
        category="TABLET",
        unit="box",
        storage_condition="AMBIENT",
        volume_per_unit=1.0,
        shelf_life_days=365,
        holding_cost_per_unit=1.0,
        waste_cost_per_unit=1.0,
        selling_price=2.0,
    )
    warehouse = Warehouse(
        code="WH-1",
        name="Warehouse",
        location="Local",
        transport_cost_per_unit=0.0,
    )
    db_session.add_all([product, warehouse])
    db_session.flush()
    zone = StorageZone(
        warehouse_id=warehouse.id,
        code="AMBIENT-1",
        storage_condition="AMBIENT",
        capacity_volume=1000.0,
    )
    db_session.add(zone)
    db_session.flush()
    db_session.add_all(
        [
            InventoryBatch(
                batch_code="LOT-1",
                item_type="PRODUCT",
                product_id=product.id,
                warehouse_id=warehouse.id,
                storage_zone_id=zone.id,
                quantity=320.0,
                unit="box",
                received_date=date(2026, 1, 1),
                expiration_date=date(2027, 1, 1),
                days_until_expiry=90,
                storage_condition="AMBIENT",
                status="AVAILABLE",
            ),
            CustomerOrder(
                order_code="ORD-1",
                customer_name="Synthetic customer",
                product_id=product.id,
                quantity=660.0,
                order_date=date(2026, 1, 1),
                due_period_index=0,
                priority="HIGH",
                backorder_penalty_per_unit=1.0,
            ),
        ]
    )
    db_session.commit()

    result = get_inventory_status(db_session)

    assert result["product_positions"] == [
        {
            "product_code": "PROD-001",
            "product_name": "Synthetic product",
            "available_quantity": 320.0,
            "open_order_quantity": 660.0,
            "open_order_count": 1,
            "unit": "box",
        }
    ]


def test_grounding_context_keeps_only_requested_product_evidence() -> None:
    context = _grounding_context(
        "Check PROD-001 stock against its orders.",
        {
            "kpis": {
                "operational_alerts": [
                    {"detail": "PROD-001 is at high stockout risk."},
                    {"detail": "Unrelated issue."},
                ]
            },
            "inventory": {
                "product_positions": [
                    {"product_code": "PROD-001", "available_quantity": 320},
                    {"product_code": "PROD-002", "available_quantity": 260},
                ],
                "available_batches": [{"large": "unneeded inventory detail"}],
            },
            "suppliers": {"suppliers": [{"large": "unneeded supplier detail"}]},
        },
    )

    assert context["product_positions"] == [
        {"product_code": "PROD-001", "available_quantity": 320}
    ]
    assert context["relevant_operational_alerts"] == [
        {"detail": "PROD-001 is at high stockout risk."}
    ]
    assert "available_batches" not in context
    assert "suppliers" not in context


def test_ollama_status_reports_missing_configured_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"models": [{"name": "gemma3:4b"}]}

    monkeypatch.setattr("app.agents.ollama.httpx.get", lambda *_args, **_kwargs: FakeResponse())
    get_settings.cache_clear()
    try:
        status = check_ollama()
    finally:
        get_settings.cache_clear()

    assert status["available"] is True
    assert status["model_available"] is False
    assert "ollama pull" in status["detail"]


def test_copilot_api_exposes_status_and_chat(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(
        "app.api.copilot.check_ollama",
        lambda: {
            "available": True,
            "model": "gemma3:4b",
            "model_available": True,
            "detail": "Configured model is available.",
        },
    )
    monkeypatch.setattr(
        "app.api.copilot.run_agent_workflow",
        lambda _db, _request: AgentResponse(
            intent="operations",
            status="completed",
            answer="Simulated operational summary.",
            tool_name="get_operational_kpis",
            tool_result={"is_simulated": True},
            execution_trace=["supervisor routed request to operations"],
        ),
    )
    try:
        client = TestClient(app)
        status = client.get("/api/v1/copilot/status")
        chat = client.post(
            "/api/v1/copilot/chat",
            json={"query": "Summarize operations"},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert status.status_code == 200
    assert status.json()["model_available"] is True
    assert chat.status_code == 200
    assert chat.json()["status"] == "completed"
    assert chat.json()["tool_result"]["is_simulated"] is True


def test_scenario_request_routes_and_compares_supplier_delay(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session.add(
        Supplier(
            code="SUP-001",
            name="Supplier A",
            region="North America",
            reliability_score=0.95,
            on_time_rate=0.9,
            payment_terms_days=30,
            is_active=True,
        )
    )
    db_session.commit()
    baseline = OptimizationRun(
        run_code="BASE-1",
        name="Baseline",
        status="OPTIMAL",
        solver_name="test",
        solve_time_seconds=0.1,
        horizon_days=7,
        purchasing_budget=1000,
        objective_value=100,
        objective_weights={},
        constraints_config={},
        cost_breakdown={"total_cost": 100.0},
        kpis={"service_level_pct": 95.0},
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
    scenario_run = OptimizationRun(
        run_code="SCENARIO-1",
        name="Scenario",
        status="OPTIMAL",
        solver_name="test",
        solve_time_seconds=0.1,
        horizon_days=7,
        purchasing_budget=1000,
        objective_value=110,
        objective_weights={},
        constraints_config={},
        cost_breakdown={"total_cost": 110.0},
        kpis={"service_level_pct": 90.0},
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
    db_session.add_all([baseline, scenario_run])
    db_session.commit()
    calls: list[object] = []

    def fake_run_optimization(_db, _args):
        return baseline

    def fake_create_scenario(_db, args):
        calls.append(args.overrides)
        record = Scenario(
            name=args.name,
            description=args.description,
            baseline_run_id=baseline.id,
            scenario_run_id=scenario_run.id,
            status="COMPLETED",
            overrides=args.overrides.model_dump(),
            comparison={},
            is_simulated=True,
        )
        db_session.add(record)
        db_session.commit()
        return record

    monkeypatch.setattr("app.agents.supervisor.run_optimization", fake_run_optimization)
    monkeypatch.setattr("app.agents.supervisor.create_scenario", fake_create_scenario)
    monkeypatch.setattr(
        "app.agents.supervisor.generate_grounded_answer",
        lambda *_: "The supplier delay reduces service by five points.",
    )

    response = run_agent_workflow(
        db_session,
        AgentRequest(query="Supplier A will deliver two days late."),
    )

    assert response.status == "completed"
    assert response.intent == "scenario"
    assert response.tool_result["total_cost_delta"] == 10.0
    assert response.tool_result["service_level_delta_pct"] == -5.0
    assert calls[0].supplier_lead_time_delta == {"SUP-001": 2}


def test_scenario_tool_error_is_returned_explicitly(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.agents.supervisor.retrieve_operational_documents",
        lambda _args: (_ for _ in ()).throw(RuntimeError("vector store unavailable")),
    )

    response = run_agent_workflow(
        db_session,
        AgentRequest(query="What does the storage SOP say?"),
    )

    assert response.status == "tool_error"
    assert response.tool_result == {"error": "vector store unavailable"}
    assert "failed" in response.execution_trace[-1]
