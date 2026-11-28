"""Stage 4 integration tests: operational KPIs, demand analysis, and optimization API endpoints."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def api_client(tmp_path: Path):
    db_file = tmp_path / "stage4_test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def override_get_db():
        session: Session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_operations_and_optimization_end_to_end_api(api_client: TestClient) -> None:
    """Verify full API flow: import synthetic data -> KPIs/demand -> run MILP -> retrieve saved run."""
    imp = api_client.post("/api/v1/data/import/synthetic")
    assert imp.status_code == 200
    assert imp.json()["status"] == "SUCCESS"

    # Descriptive KPIs
    kpi_resp = api_client.get("/api/v1/operations/kpis")
    assert kpi_resp.status_code == 200
    kpis = kpi_resp.json()
    assert kpis["is_simulated"] is True
    assert kpis["data_classification"] == "simulated"
    assert kpis["total_customer_orders"] == 36
    assert kpis["open_orders_count"] == 36
    assert kpis["total_ordered_units"] is None
    assert len(kpis["total_ordered_by_unit"]) > 1
    assert kpis["historical_demand_units"] is None
    assert len(kpis["historical_demand_units_by_unit"]) > 1
    assert kpis["forecasted_demand_7d"] is None
    assert len(kpis["forecasted_demand_7d_by_unit"]) > 1
    assert kpis["stock_coverage_days"] is not None
    assert 0 < kpis["orders_at_risk_count"] <= kpis["open_orders_count"]
    assert kpis["raw_material_shortage_count"] >= 1
    assert kpis["order_fulfillment_rate_pct"] is None
    assert kpis["inventory_value"] is None
    assert kpis["raw_material_inventory_value"] > 0
    assert kpis["materials_below_reorder_threshold_count"] is None
    assert kpis["procurement_expenditure"] is None
    assert kpis["purchase_order_commitments"] > 0
    assert kpis["production_capacity_utilization_pct"] is None
    assert len(kpis["operational_alerts"]) >= 1

    # Demand analysis
    dem_resp = api_client.get("/api/v1/operations/demand")
    assert dem_resp.status_code == 200
    dem = dem_resp.json()
    assert len(dem["products"]) == 12
    assert len(dem["history_series"]) == 30
    assert dem["data_classification"] == "simulated"
    assert all(product["forecast_horizon_total"] is not None for product in dem["products"])
    demand_14d = api_client.get("/api/v1/operations/demand?horizon_days=14").json()
    assert demand_14d["horizon_days"] == 14
    assert all(
        product["forecast_horizon_total"]
        == pytest.approx(product["forecast_7d_total"] * 2, abs=0.02)
        for product in demand_14d["products"]
    )

    # Procurement, Production, Inventory inspection endpoints
    for path in ("/procurement", "/production", "/inventory"):
        response = api_client.get(f"/api/v1/operations{path}")
        assert response.status_code == 200
        assert response.json()["data_classification"] == "simulated"

    # Execute MILP Optimization
    run_resp = api_client.post(
        "/api/v1/optimization/run",
        json={"name": "Stage 4 Baseline Test", "horizon_days": 7},
    )
    assert run_resp.status_code == 200
    run = run_resp.json()
    assert run["status"] in ("OPTIMAL", "FEASIBLE")
    assert run["validation_report"]["is_valid"] is True
    assert run["cost_breakdown"]["total_cost"] <= run["baseline_cost_breakdown"]["total_cost"]
    assert len(run["production_plan"]) > 0
    assert len(run["procurement_plan"]) > 0
    assert len(run["order_allocations"]) == 36
    planned_kpis = api_client.get("/api/v1/operations/kpis").json()
    assert planned_kpis["production_capacity_utilization_pct"] is not None
    assert planned_kpis["production_capacity_utilization_run_code"] == run["run_code"]

    # Retrieve persisted runs
    list_resp = api_client.get("/api/v1/optimization/runs")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    detail_resp = api_client.get(f"/api/v1/optimization/runs/{run['id']}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["run_code"] == run["run_code"]

    # Low budget ($500) constrains procurement and reduces service level
    low_resp = api_client.post(
        "/api/v1/optimization/run",
        json={"name": "Tight Budget", "horizon_days": 7, "purchasing_budget": 500.0},
    )
    assert low_resp.status_code == 200
    low = low_resp.json()
    assert low["status"] in ("OPTIMAL", "FEASIBLE")
    assert low["kpis"]["service_level_pct"] < run["kpis"]["service_level_pct"]
    assert low["kpis"]["total_procurement_spend"] <= 500.0 + 1e-4

    # Trigger genuine INFEASIBLE case via cold-chain zone capacity squeeze
    from app.models.master_data import StorageZone
    from sqlalchemy import update

    # Access overridden session to squeeze COLD capacity to 1.0
    gen = app.dependency_overrides[get_db]()
    sess = next(gen)
    try:
        sess.execute(
            update(StorageZone)
            .where(StorageZone.storage_condition == "COLD")
            .values(capacity_volume=1.0)
        )
        sess.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    inf_resp = api_client.post(
        "/api/v1/optimization/run",
        json={"name": "Cold Chain Bottleneck", "horizon_days": 7},
    )
    assert inf_resp.status_code == 200
    inf = inf_resp.json()
    assert inf["status"] == "INFEASIBLE"
    assert len(inf["infeasibility_reasons"]) >= 1


def test_kpi_and_demand_date_filters_are_inclusive_and_expose_missing_data(
    api_client: TestClient,
) -> None:
    assert api_client.post("/api/v1/data/import/synthetic").status_code == 200

    single_day_kpis = api_client.get(
        "/api/v1/operations/kpis",
        params={"start_date": "2026-11-29", "end_date": "2026-11-29"},
    ).json()
    assert single_day_kpis["total_customer_orders"] == 36
    assert sum(single_day_kpis["historical_demand_units_by_unit"].values()) > 0
    assert single_day_kpis["forecasted_demand_horizon"] is None

    single_day_demand = api_client.get(
        "/api/v1/operations/demand",
        params={"start_date": "2026-11-29", "end_date": "2026-11-29", "horizon_days": 14},
    ).json()
    assert len(single_day_demand["history_series"]) == 1
    assert all(product["insufficient_history"] for product in single_day_demand["products"])
    assert all(product["forecast_horizon_total"] is None for product in single_day_demand["products"])
    assert all(product["forecast_7d_total"] is None for product in single_day_demand["products"])

    unmapped_po_window = api_client.get(
        "/api/v1/operations/kpis",
        params={"start_date": "2026-12-01", "end_date": "2026-12-07"},
    ).json()
    assert unmapped_po_window["total_customer_orders"] == 0
    assert unmapped_po_window["historical_demand_units"] == 0
    assert unmapped_po_window["purchase_order_commitments"] is None
    assert unmapped_po_window["undated_procurement_value"] > 0
    assert unmapped_po_window["raw_material_inventory_value"] == single_day_kpis["raw_material_inventory_value"]

    invalid_range = api_client.get(
        "/api/v1/operations/kpis",
        params={"start_date": "2026-12-02", "end_date": "2026-12-01"},
    )
    assert invalid_range.status_code == 422


def test_kpis_report_no_data_without_fabricating_forecasts(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/operations/kpis")
    assert response.status_code == 200
    kpis = response.json()
    assert kpis["data_classification"] == "no_data"
    assert kpis["is_simulated"] is False
    assert kpis["total_customer_orders"] == 0
    assert kpis["forecasted_demand_7d"] is None
    assert kpis["inventory_value"] is None


def test_strategy_comparison_and_sensitivity_persist_validated_runs(api_client: TestClient) -> None:
    assert api_client.post("/api/v1/data/import/synthetic").status_code == 200

    comparison_response = api_client.post(
        "/api/v1/optimization/compare",
        json={
            "name": "Phase 5 comparison test",
            "horizon_days": 7,
            "time_limit_seconds": 30,
            "minimum_service_level_pct": 90,
        },
    )
    assert comparison_response.status_code == 200, comparison_response.text
    comparison = comparison_response.json()
    assert len(comparison["results"]) == 4
    assert len(comparison["pareto_frontier"]) >= 1
    assert "total_cost" in comparison["pareto_dimensions"]
    assert {run["comparison_group_id"] for run in comparison["results"]} == {
        comparison["comparison_id"]
    }
    assert {run["objective_strategy"] for run in comparison["results"]} == {
        "COST",
        "FULFILLMENT",
        "INVENTORY",
        "RISK",
    }
    for run in comparison["results"]:
        assert run["objective_units"]
        if run["status"] in {"OPTIMAL", "FEASIBLE"}:
            assert run["validation_report"]["is_valid"] is True

    sensitivity_response = api_client.post(
        "/api/v1/optimization/sensitivity",
        json={
            "name": "Budget sensitivity test",
            "horizon_days": 7,
            "time_limit_seconds": 30,
            "strategy": "COST",
            "minimum_service_level_pct": 90,
            "assumptions": {"budget_multiplier": 1.1},
        },
    )
    assert sensitivity_response.status_code == 200, sensitivity_response.text
    sensitivity = sensitivity_response.json()
    assert sensitivity["baseline"]["comparison_group_id"] == sensitivity["comparison_id"]
    assert sensitivity["adjusted"]["comparison_group_id"] == sensitivity["comparison_id"]
    if (
        sensitivity["baseline"]["status"] in {"OPTIMAL", "FEASIBLE"}
        and sensitivity["adjusted"]["status"] in {"OPTIMAL", "FEASIBLE"}
    ):
        assert sensitivity["deltas"]["total_cost"] == pytest.approx(
            sensitivity["adjusted"]["cost_breakdown"]["total_cost"]
            - sensitivity["baseline"]["cost_breakdown"]["total_cost"],
            abs=0.02,
        )


def test_strategy_comparison_rejects_duplicate_strategies(api_client: TestClient) -> None:
    assert api_client.post("/api/v1/data/import/synthetic").status_code == 200
    response = api_client.post(
        "/api/v1/optimization/compare",
        json={"strategies": ["COST", "COST"]},
    )
    assert response.status_code == 422
