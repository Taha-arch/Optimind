"""Service bridging PostgreSQL operational state to the pure OR engine and persisting runs."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.master_data import (
    BOMItem,
    LineCapability,
    ProductionLine,
    Product,
    RawMaterial,
    StorageZone,
    Supplier,
    SupplierMaterial,
    Warehouse,
)
from app.models.operations import CompanyBudget, CustomerOrder, InventoryBatch, PurchaseOrder
from app.models.optimization import OptimizationRun
from app.or_engine.heuristic import run_baseline_heuristic
from app.or_engine.schemas import (
    BOMSpec,
    CustomerOrderSpec,
    InTransitPOSpec,
    InventoryBatchSpec,
    LineCapabilitySpec,
    OptimizationProblemInput,
    ProductSpec,
    ProductionLineSpec,
    RawMaterialSpec,
    SolverConfig,
    StorageZoneSpec,
    SupplierContractSpec,
    WarehouseSpec,
)
from app.or_engine.solver import solve_optimization_problem
from app.schemas.optimization import OptimizationRunRequest


def build_problem_from_db(
    db: Session,
    req: OptimizationRunRequest,
    overrides: dict[str, Any] | None = None,
) -> OptimizationProblemInput:
    """Translate current PostgreSQL operational state (+ optional scenario overrides) into OR input."""
    ov = overrides or {}

    products = list(db.scalars(select(Product).order_by(Product.code)).all())
    materials = list(db.scalars(select(RawMaterial).order_by(RawMaterial.code)).all())
    boms = list(db.scalars(select(BOMItem)).all())
    suppliers = {s.id: s for s in db.scalars(select(Supplier)).all()}
    sup_mats = list(db.scalars(select(SupplierMaterial)).all())
    lines = list(db.scalars(select(ProductionLine).order_by(ProductionLine.code)).all())
    caps = list(db.scalars(select(LineCapability)).all())
    warehouses = {w.id: w for w in db.scalars(select(Warehouse)).all()}
    zones = list(db.scalars(select(StorageZone)).all())
    batches = list(db.scalars(select(InventoryBatch)).all())
    orders = list(db.scalars(select(CustomerOrder)).all())
    pos = list(db.scalars(select(PurchaseOrder).where(PurchaseOrder.status == "IN_TRANSIT")).all())
    budget_row = db.scalar(select(CompanyBudget))

    prod_by_id = {p.id: p for p in products}
    mat_by_id = {m.id: m for m in materials}
    line_by_id = {l.id: l for l in lines}

    base_budget = req.purchasing_budget or (
        budget_row.total_purchasing_budget if budget_row else 100000.0
    )
    if "budget_multiplier" in ov:
        base_budget = base_budget * float(ov["budget_multiplier"])
    if "purchasing_budget" in ov:
        base_budget = float(ov["purchasing_budget"])

    # Supplier overrides: lead_time_delta_by_supplier, price_multiplier_by_material, disabled_suppliers
    lt_delta_sup: dict[str, int] = ov.get("supplier_lead_time_delta", {})
    price_mult_mat: dict[str, float] = ov.get("material_price_multiplier", {})
    disabled_sups: set[str] = set(ov.get("disabled_suppliers", []))
    disabled_lines: set[str] = set(ov.get("disabled_lines", []))
    demand_mult: float = float(ov.get("demand_multiplier", 1.0))
    capacity_mult: float = float(ov.get("production_capacity_multiplier", 1.0))
    raw_availability_mult: float = float(ov.get("raw_material_availability_multiplier", 1.0))

    contract_specs: list[SupplierContractSpec] = []
    for sm in sup_mats:
        sup = suppliers[sm.supplier_id]
        mat = mat_by_id[sm.raw_material_id]
        extra_lt = int(lt_delta_sup.get(sup.code, 0))
        price_mult = float(price_mult_mat.get(mat.code, price_mult_mat.get("ALL", 1.0)))
        contract_specs.append(
            SupplierContractSpec(
                supplier_code=sup.code,
                supplier_name=sup.name,
                raw_material_code=mat.code,
                unit_price=round(sm.unit_price * price_mult, 4),
                lead_time_days=max(0, sm.lead_time_days + extra_lt),
                moq=sm.moq,
                max_daily_capacity=sm.max_daily_capacity,
                is_active=sup.is_active and (sup.code not in disabled_sups),
                reliability_score=sup.reliability_score,
                on_time_rate=sup.on_time_rate,
            )
        )

    line_specs = [
        ProductionLineSpec(
            code=l.code,
            name=l.name,
            regular_hours_per_day=l.regular_hours_per_day * capacity_mult,
            max_overtime_hours_per_day=l.max_overtime_hours_per_day * capacity_mult,
            overtime_cost_per_hour=l.overtime_cost_per_hour,
            is_active=l.is_active and (l.code not in disabled_lines),
        )
        for l in lines
    ]

    order_specs = [
        CustomerOrderSpec(
            order_code=o.order_code,
            customer_name=o.customer_name,
            product_code=prod_by_id[o.product_id].code,
            quantity=round(o.quantity * demand_mult, 2),
            due_period_index=o.due_period_index,
            priority=o.priority,  # type: ignore[arg-type]
            backorder_penalty_per_unit=o.backorder_penalty_per_unit,
            allow_partial=o.allow_partial,
        )
        for o in orders
    ]

    # Also apply supplier delay to in-transit POs from delayed supplier if specified
    po_specs = []
    for po in pos:
        sup = suppliers[po.supplier_id]
        extra_lt = int(lt_delta_sup.get(sup.code, 0))
        po_specs.append(
            InTransitPOSpec(
                po_code=po.po_code,
                raw_material_code=mat_by_id[po.raw_material_id].code,
                quantity=po.quantity * raw_availability_mult,
                arrival_period_index=max(0, po.expected_arrival_period_index + extra_lt),
            )
        )

    return OptimizationProblemInput(
        config=SolverConfig(
            horizon_days=req.horizon_days,
            purchasing_budget=round(base_budget, 2),
            time_limit_seconds=req.time_limit_seconds,
            mip_gap=req.mip_gap,
            objective_strategy=req.objective_strategy,
            objective_weights=req.objective_weights,
            minimum_service_level_pct=(
                ov.get("minimum_service_level_pct")
                if ov.get("minimum_service_level_pct") is not None
                else req.minimum_service_level_pct
            ),
            minimum_ending_inventory_by_product=ov.get(
                "minimum_ending_inventory_by_product"
            )
            or req.minimum_ending_inventory_by_product,
            minimum_ending_inventory_by_material=ov.get(
                "minimum_ending_inventory_by_material"
            )
            or req.minimum_ending_inventory_by_material,
            constraints=req.constraints,
        ),
        products=[
            ProductSpec(
                code=p.code,
                name=p.name,
                unit=p.unit,
                storage_condition=p.storage_condition,  # type: ignore[arg-type]
                volume_per_unit=p.volume_per_unit,
                shelf_life_days=p.shelf_life_days,
                holding_cost_per_unit=p.holding_cost_per_unit,
                waste_cost_per_unit=p.waste_cost_per_unit,
            )
            for p in products
        ],
        raw_materials=[
            RawMaterialSpec(
                code=m.code,
                name=m.name,
                unit=m.unit,
                storage_condition=m.storage_condition,  # type: ignore[arg-type]
                volume_per_unit=m.volume_per_unit,
                shelf_life_days=m.shelf_life_days,
                holding_cost_per_unit=m.holding_cost_per_unit,
                waste_cost_per_unit=m.waste_cost_per_unit,
            )
            for m in materials
        ],
        bom_items=[
            BOMSpec(
                product_code=prod_by_id[b.product_id].code,
                raw_material_code=mat_by_id[b.raw_material_id].code,
                quantity_per_unit=b.quantity_per_unit,
            )
            for b in boms
        ],
        supplier_contracts=contract_specs,
        production_lines=line_specs,
        line_capabilities=[
            LineCapabilitySpec(
                line_code=line_by_id[c.line_id].code,
                product_code=prod_by_id[c.product_id].code,
                production_rate_per_hour=c.production_rate_per_hour,
                production_cost_per_unit=c.production_cost_per_unit,
                setup_cost=c.setup_cost,
            )
            for c in caps
        ],
        warehouses=[
            WarehouseSpec(
                code=w.code,
                name=w.name,
                transport_cost_per_unit=w.transport_cost_per_unit,
            )
            for w in warehouses.values()
        ],
        storage_zones=[
            StorageZoneSpec(
                warehouse_code=warehouses[z.warehouse_id].code,
                code=z.code,
                storage_condition=z.storage_condition,  # type: ignore[arg-type]
                capacity_volume=z.capacity_volume,
            )
            for z in zones
        ],
        inventory_batches=[
            InventoryBatchSpec(
                batch_code=b.batch_code,
                item_type=b.item_type,  # type: ignore[arg-type]
                item_code=(
                    prod_by_id[b.product_id].code
                    if b.item_type == "PRODUCT" and b.product_id
                    else mat_by_id[b.raw_material_id].code  # type: ignore[index]
                ),
                warehouse_code=warehouses[b.warehouse_id].code,
                storage_condition=b.storage_condition,  # type: ignore[arg-type]
                quantity=(
                    b.quantity * raw_availability_mult
                    if b.item_type == "RAW_MATERIAL"
                    else b.quantity
                ),
                days_until_expiry=b.days_until_expiry,
                status=b.status,
            )
            for b in batches
        ],
        customer_orders=order_specs,
        in_transit_pos=po_specs,
    )


def execute_optimization_run(
    db: Session,
    req: OptimizationRunRequest,
    overrides: dict[str, Any] | None = None,
    comparison_group_id: str | None = None,
    problem_override: OptimizationProblemInput | None = None,
) -> OptimizationRun:
    """Build problem from DB, solve MILP + baseline heuristic, and persist OptimizationRun."""
    effective_overrides = overrides
    if effective_overrides is None and req.assumptions is not None:
        effective_overrides = req.assumptions.model_dump()
    problem = problem_override or build_problem_from_db(db, req, overrides=effective_overrides)
    solution = solve_optimization_problem(problem)
    baseline = run_baseline_heuristic(problem)

    run_code = f"OPT-{uuid.uuid4().hex[:8].upper()}"
    db_run = OptimizationRun(
        run_code=run_code,
        name=req.name,
        scenario_id=req.scenario_id,
        objective_strategy=solution.objective_strategy.value,
        objective_units=solution.objective_units,
        comparison_group_id=comparison_group_id,
        status=solution.status.value,
        solver_name=solution.solver_name,
        solve_time_seconds=solution.solve_time_seconds,
        horizon_days=problem.config.horizon_days,
        purchasing_budget=problem.config.purchasing_budget,
        objective_value=solution.objective_value,
        objective_weights=req.objective_weights.model_dump(),
        constraints_config={
            **req.constraints.model_dump(),
            "minimum_service_level_pct": problem.config.minimum_service_level_pct,
            "minimum_ending_inventory_by_product": problem.config.minimum_ending_inventory_by_product,
            "minimum_ending_inventory_by_material": problem.config.minimum_ending_inventory_by_material,
        },
        cost_breakdown=solution.cost_breakdown.model_dump(),
        kpis=solution.kpis.model_dump(),
        baseline_cost_breakdown=baseline.cost_breakdown.model_dump(),
        baseline_kpis=baseline.kpis.model_dump(),
        production_plan=[item.model_dump() for item in solution.production_plan],
        procurement_plan=[item.model_dump() for item in solution.procurement_plan],
        inventory_trajectory=[item.model_dump() for item in solution.inventory_trajectory],
        order_allocations=[item.model_dump() for item in solution.order_allocations],
        line_utilization=[item.model_dump() for item in solution.line_utilization],
        infeasibility_reasons=solution.infeasibility_reasons,
        validation_report=solution.validation.model_dump(),
        is_simulated=True,
    )
    db.add(db_run)
    db.commit()
    db.refresh(db_run)
    return db_run
