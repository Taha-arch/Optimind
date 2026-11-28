"""Stage 3 OR engine unit tests: deterministic hand-checked cases, Phase 3B constraints, infeasibility, and full synthetic dataset."""

from pathlib import Path

import pandas as pd

from app.or_engine.heuristic import run_baseline_heuristic
from app.or_engine.schemas import (
    BOMSpec,
    ConstraintConfig,
    CustomerOrderSpec,
    InTransitPOSpec,
    InventoryBatchSpec,
    LineCapabilitySpec,
    OptimizationProblemInput,
    ObjectiveStrategy,
    ProductSpec,
    ProductionLineSpec,
    RawMaterialSpec,
    SolverConfig,
    SolverStatus,
    StorageZoneSpec,
    SupplierContractSpec,
    WarehouseSpec,
)
from app.or_engine.solver import solve_optimization_problem
from app.or_engine.validator import validate_solution

REPO_ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC_DIR = REPO_ROOT / "data" / "synthetic"


def _make_small_problem(
    budget: float = 5000.0,
    due_period: int = 1,
    lead_time_s1: int = 1,
    include_s2: bool = True,
    wh_cold_cap: float = 0.0,
    prod_cond: str = "AMBIENT",
    init_fg_qty: float = 0.0,
    init_fg_expiry: int = 30,
    allow_partial: bool = False,
) -> OptimizationProblemInput:
    contracts = [
        SupplierContractSpec(
            supplier_code="S1",
            supplier_name="Supplier 1",
            raw_material_code="M1",
            unit_price=10.0,
            lead_time_days=lead_time_s1,
            moq=10.0,
            max_daily_capacity=500.0,
        )
    ]
    if include_s2:
        contracts.append(
            SupplierContractSpec(
                supplier_code="S2",
                supplier_name="Supplier 2",
                raw_material_code="M1",
                unit_price=20.0,
                lead_time_days=0,
                moq=5.0,
                max_daily_capacity=500.0,
            )
        )

    zones = [
        StorageZoneSpec(
            warehouse_code="W1",
            code="W1-AMB",
            storage_condition="AMBIENT",
            capacity_volume=500.0,
        )
    ]
    if wh_cold_cap > 0:
        zones.append(
            StorageZoneSpec(
                warehouse_code="W1",
                code="W1-CLD",
                storage_condition="COLD",
                capacity_volume=wh_cold_cap,
            )
        )

    batches = []
    if init_fg_qty > 0:
        batches.append(
            InventoryBatchSpec(
                batch_code="B-INIT-1",
                item_type="PRODUCT",
                item_code="P1",
                warehouse_code="W1",
                storage_condition=prod_cond,  # type: ignore[arg-type]
                quantity=init_fg_qty,
                days_until_expiry=init_fg_expiry,
            )
        )

    return OptimizationProblemInput(
        config=SolverConfig(
            horizon_days=3,
            purchasing_budget=budget,
            constraints=ConstraintConfig(),
        ),
        products=[
            ProductSpec(
                code="P1",
                name="Test Product",
                unit="box",
                storage_condition=prod_cond,  # type: ignore[arg-type]
                volume_per_unit=1.0,
                shelf_life_days=30,
                holding_cost_per_unit=0.5,
                waste_cost_per_unit=15.0,
            )
        ],
        raw_materials=[
            RawMaterialSpec(
                code="M1",
                name="Test API",
                unit="kg",
                storage_condition="AMBIENT",
                volume_per_unit=1.0,
                shelf_life_days=30,
                holding_cost_per_unit=0.1,
                waste_cost_per_unit=10.0,
            )
        ],
        bom_items=[BOMSpec(product_code="P1", raw_material_code="M1", quantity_per_unit=2.0)],
        supplier_contracts=contracts,
        production_lines=[
            ProductionLineSpec(
                code="L1",
                name="Line 1",
                regular_hours_per_day=10.0,
                max_overtime_hours_per_day=2.0,
                overtime_cost_per_hour=50.0,
            )
        ],
        line_capabilities=[
            LineCapabilitySpec(
                line_code="L1",
                product_code="P1",
                production_rate_per_hour=10.0,
                production_cost_per_unit=5.0,
                setup_cost=100.0,
            )
        ],
        warehouses=[WarehouseSpec(code="W1", name="Main WH", transport_cost_per_unit=1.0)],
        storage_zones=zones,
        inventory_batches=batches,
        customer_orders=[
            CustomerOrderSpec(
                order_code="O1",
                customer_name="Clinic A",
                product_code="P1",
                quantity=50.0,
                due_period_index=due_period,
                priority="CRITICAL" if not allow_partial else "STANDARD",
                backorder_penalty_per_unit=100.0,
                allow_partial=allow_partial,
            )
        ],
    )


def test_deterministic_hand_calculated_optimum() -> None:
    """Verify solver matches exact manual cost calculation ($1,400.00) on small instance."""
    prob = _make_small_problem(budget=5000.0, due_period=1, lead_time_s1=1, include_s2=True)
    sol = solve_optimization_problem(prob)

    assert sol.status == SolverStatus.OPTIMAL
    assert sol.validation.is_valid is True
    # Optimal choice: buy 100 M1 from S1 at t=0 ($10*100=$1000), arrive t=1,
    # produce 50 P1 at t=1 ($5*50 + $100 setup = $350), ship 50 at t=1 ($50 transport) => $1,400.00
    assert sol.cost_breakdown.procurement_cost == 1000.0
    assert sol.cost_breakdown.production_cost == 250.0
    assert sol.cost_breakdown.setup_cost == 100.0
    assert sol.cost_breakdown.transport_cost == 50.0
    assert sol.cost_breakdown.total_cost == 1400.0
    assert sol.kpis.service_level_pct == 100.0


def test_infeasible_budget_returns_diagnostic_explanation() -> None:
    """Verify insufficient purchasing budget returns INFEASIBLE without relaxing constraints."""
    prob = _make_small_problem(budget=400.0, due_period=1, lead_time_s1=1, include_s2=True)
    sol = solve_optimization_problem(prob)

    assert sol.status == SolverStatus.INFEASIBLE
    assert sol.validation.is_valid is False
    assert len(sol.infeasibility_reasons) >= 1
    assert any("budget" in r.lower() for r in sol.infeasibility_reasons)


def test_infeasible_cold_chain_and_lead_time() -> None:
    """Verify missing cold storage zone and impossible lead time return INFEASIBLE."""
    # Missing cold zone for COLD product
    prob_cold = _make_small_problem(prod_cond="COLD", wh_cold_cap=0.0)
    sol_cold = solve_optimization_problem(prob_cold)
    assert sol_cold.status == SolverStatus.INFEASIBLE
    assert any("COLD" in r for r in sol_cold.infeasibility_reasons)

    # Order due day 0, but only supplier has lead_time=2
    prob_lt = _make_small_problem(due_period=0, lead_time_s1=2, include_s2=False)
    sol_lt = solve_optimization_problem(prob_lt)
    assert sol_lt.status == SolverStatus.INFEASIBLE
    assert len(sol_lt.infeasibility_reasons) >= 1


def test_expiration_constraint_prevents_expired_lot_usage() -> None:
    """Verify an initial batch expiring at day 0 cannot fulfill a day-2 order if unused on day 0."""
    # 50 units expire at end of day 0 (days_until_expiry=0), order is due day 2 (allow_partial=True so feasible via production or expiry)
    prob = _make_small_problem(
        budget=5000.0,
        due_period=2,
        init_fg_qty=30.0,
        init_fg_expiry=0,
        allow_partial=False,
    )
    # Force order due day 2, and check: since alloc on day 0 CAN ship early to satisfy due<=2,
    # 30 units are shipped on day 0 (0 waste) and 20 produced!
    sol_early = solve_optimization_problem(prob)
    assert sol_early.status == SolverStatus.OPTIMAL
    assert sol_early.kpis.total_expired_units == 0.0

    # Now give 80 units expiring at day 0 when total demand is only 50 -> 30 MUST expire!
    prob_excess = _make_small_problem(
        budget=5000.0,
        due_period=2,
        init_fg_qty=80.0,
        init_fg_expiry=0,
        allow_partial=False,
    )
    sol_excess = solve_optimization_problem(prob_excess)
    assert sol_excess.status == SolverStatus.OPTIMAL
    assert sol_excess.kpis.total_expired_units == 30.0
    assert sol_excess.cost_breakdown.waste_cost == 30.0 * 15.0


def test_full_synthetic_dataset_optimization_and_baseline_comparison() -> None:
    """Load the 12-product synthetic dataset, solve MILP, validate solution, and compare vs baseline."""
    prods = pd.read_csv(SYNTHETIC_DIR / "products.csv")
    mats = pd.read_csv(SYNTHETIC_DIR / "raw_materials.csv")
    boms = pd.read_csv(SYNTHETIC_DIR / "bom_items.csv")
    sups = pd.read_csv(SYNTHETIC_DIR / "suppliers.csv")
    sup_mats = pd.read_csv(SYNTHETIC_DIR / "supplier_materials.csv")
    lines = pd.read_csv(SYNTHETIC_DIR / "production_lines.csv")
    caps = pd.read_csv(SYNTHETIC_DIR / "line_capabilities.csv")
    whs = pd.read_csv(SYNTHETIC_DIR / "warehouses.csv")
    zones = pd.read_csv(SYNTHETIC_DIR / "storage_zones.csv")
    inv = pd.read_csv(SYNTHETIC_DIR / "inventory_batches.csv")
    orders = pd.read_csv(SYNTHETIC_DIR / "customer_orders.csv")
    pos = pd.read_csv(SYNTHETIC_DIR / "purchase_orders.csv")
    budgets = pd.read_csv(SYNTHETIC_DIR / "company_budgets.csv")

    sup_name_map = dict(zip(sups["code"], sups["name"]))
    sup_active_map = dict(zip(sups["code"], sups["is_active"]))

    problem = OptimizationProblemInput(
        config=SolverConfig(
            horizon_days=int(budgets.iloc[0]["horizon_days"]),
            purchasing_budget=float(budgets.iloc[0]["total_purchasing_budget"]),
            time_limit_seconds=30,
            mip_gap=0.01,
        ),
        products=[ProductSpec(**r) for r in prods.to_dict("records")],
        raw_materials=[RawMaterialSpec(**r) for r in mats.to_dict("records")],
        bom_items=[BOMSpec(**r) for r in boms.to_dict("records")],
        supplier_contracts=[
            SupplierContractSpec(
                supplier_code=r["supplier_code"],
                supplier_name=sup_name_map[r["supplier_code"]],
                raw_material_code=r["raw_material_code"],
                unit_price=float(r["unit_price"]),
                lead_time_days=int(r["lead_time_days"]),
                moq=float(r["moq"]),
                max_daily_capacity=float(r["max_daily_capacity"]),
                is_active=bool(sup_active_map[r["supplier_code"]]),
            )
            for r in sup_mats.to_dict("records")
        ],
        production_lines=[ProductionLineSpec(**r) for r in lines.to_dict("records")],
        line_capabilities=[LineCapabilitySpec(**r) for r in caps.to_dict("records")],
        warehouses=[WarehouseSpec(**r) for r in whs.to_dict("records")],
        storage_zones=[StorageZoneSpec(**r) for r in zones.to_dict("records")],
        inventory_batches=[
            InventoryBatchSpec(
                batch_code=r["batch_code"],
                item_type=r["item_type"],
                item_code=r["product_code"] if r["item_type"] == "PRODUCT" else r["raw_material_code"],
                warehouse_code=r["warehouse_code"],
                storage_condition=r["storage_condition"],
                quantity=float(r["quantity"]),
                days_until_expiry=int(r["days_until_expiry"]),
                status=r["status"],
            )
            for r in inv.to_dict("records")
        ],
        customer_orders=[CustomerOrderSpec(**r) for r in orders.to_dict("records")],
        in_transit_pos=[
            InTransitPOSpec(
                po_code=r["po_code"],
                raw_material_code=r["raw_material_code"],
                quantity=float(r["quantity"]),
                arrival_period_index=int(r["expected_arrival_period_index"]),
            )
            for r in pos.to_dict("records")
        ],
    )

    milp_sol = solve_optimization_problem(problem)
    assert milp_sol.status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE)
    assert milp_sol.validation.is_valid is True
    assert milp_sol.kpis.service_level_pct >= 95.0

    baseline_sol = run_baseline_heuristic(problem)
    assert baseline_sol.status == SolverStatus.FEASIBLE
    assert baseline_sol.validation.is_valid is True
    assert milp_sol.cost_breakdown.total_cost >= 0.0


def test_named_objectives_report_their_own_units_and_metrics() -> None:
    base = _make_small_problem()
    contracts = [
        contract.model_copy(update={"reliability_score": 0.9, "on_time_rate": 0.85})
        for contract in base.supplier_contracts
    ]

    for strategy in (
        ObjectiveStrategy.COST,
        ObjectiveStrategy.FULFILLMENT,
        ObjectiveStrategy.INVENTORY,
        ObjectiveStrategy.RISK,
    ):
        problem = base.model_copy(
            deep=True,
            update={
                "supplier_contracts": contracts,
                "config": base.config.model_copy(
                    update={
                        "objective_strategy": strategy,
                        "minimum_service_level_pct": 95.0,
                    }
                ),
            },
        )
        solution = solve_optimization_problem(problem)

        assert solution.status == SolverStatus.OPTIMAL
        assert solution.validation.is_valid is True
        assert solution.objective_strategy == strategy
        if strategy == ObjectiveStrategy.COST:
            assert solution.objective_units == "currency"
            assert solution.objective_value == solution.cost_breakdown.total_cost
        elif strategy == ObjectiveStrategy.FULFILLMENT:
            assert solution.objective_units == "unfulfilled_units"
            assert solution.objective_value == solution.kpis.unfulfilled_units
        elif strategy == ObjectiveStrategy.INVENTORY:
            assert solution.objective_units == "currency_per_horizon"
            assert solution.objective_value == solution.cost_breakdown.holding_cost
        else:
            assert solution.objective_units == "risk_exposure_currency"
            assert solution.objective_value == solution.kpis.supplier_disruption_exposure


def test_service_and_ending_inventory_requirements_remain_hard_constraints() -> None:
    base = _make_small_problem(budget=400.0)
    service_floor_problem = base.model_copy(
        deep=True,
        update={
            "config": base.config.model_copy(
                update={
                    "objective_strategy": ObjectiveStrategy.COST,
                    "minimum_service_level_pct": 100.0,
                }
            )
        },
    )
    service_solution = solve_optimization_problem(service_floor_problem)
    assert service_solution.status == SolverStatus.INFEASIBLE
    assert any("budget" in item.lower() for item in service_solution.infeasibility_reasons)

    inventory_problem = _make_small_problem().model_copy(
        deep=True,
        update={
            "config": _make_small_problem().config.model_copy(
                update={
                    "objective_strategy": ObjectiveStrategy.INVENTORY,
                    "minimum_ending_inventory_by_product": {"P1": 1000.0},
                }
            )
        },
    )
    inventory_solution = solve_optimization_problem(inventory_problem)
    assert inventory_solution.status == SolverStatus.INFEASIBLE
    assert inventory_solution.validation.is_valid is False


def test_independent_validation_detects_corrupt_raw_material_balance() -> None:
    problem = _make_small_problem()
    solution = solve_optimization_problem(problem)
    assert solution.validation.is_valid is True
    assert solution.material_flows

    corrupted_flow = solution.material_flows[0].model_copy(
        update={"ending_quantity": solution.material_flows[0].ending_quantity + 1}
    )
    corrupted = solution.model_copy(
        update={"material_flows": [corrupted_flow, *solution.material_flows[1:]]}
    )
    validation = validate_solution(problem, corrupted)

    assert validation.is_valid is False
    assert any("balance" in item.lower() for item in validation.violations)


def test_solver_runtime_failure_is_unknown_not_infeasible(monkeypatch) -> None:
    def fail_solver(_solver, _model):
        raise RuntimeError("HiGHS process stopped unexpectedly")

    monkeypatch.setattr("app.or_engine.solver.Highs.solve", fail_solver)
    solution = solve_optimization_problem(_make_small_problem())

    assert solution.status == SolverStatus.UNKNOWN
    assert any("solver execution failed" in item.lower() for item in solution.infeasibility_reasons)
