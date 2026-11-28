"""Input parameter validation and post-solve mathematical verification."""

from __future__ import annotations

import math
from collections import defaultdict

from app.or_engine.schemas import (
    ObjectiveStrategy,
    OptimizationProblemInput,
    OptimizationSolutionOutput,
    SolverStatus,
    ValidationReport,
)


def validate_problem_input(problem: OptimizationProblemInput) -> list[str]:
    """Check structural consistency of OR input parameters before building the MILP."""
    errors: list[str] = []
    prod_codes = {p.code for p in problem.products}
    mat_codes = {m.code for m in problem.raw_materials}
    line_codes = {l.code for l in problem.production_lines}
    wh_codes = {w.code for w in problem.warehouses}

    for label, codes in (
        ("product", [p.code for p in problem.products]),
        ("raw material", [m.code for m in problem.raw_materials]),
        ("production line", [line.code for line in problem.production_lines]),
        ("warehouse", [warehouse.code for warehouse in problem.warehouses]),
        ("order", [order.order_code for order in problem.customer_orders]),
    ):
        if len(codes) != len(set(codes)):
            errors.append(f"Problem contains duplicate {label} codes.")

    if not prod_codes:
        errors.append("Problem must include at least one product.")
    if not wh_codes:
        errors.append("Problem must include at least one warehouse.")

    for b in problem.bom_items:
        if b.product_code not in prod_codes:
            errors.append(f"BOM references unknown product '{b.product_code}'.")
        if b.raw_material_code not in mat_codes:
            errors.append(f"BOM references unknown raw material '{b.raw_material_code}'.")

    for c in problem.supplier_contracts:
        if c.raw_material_code not in mat_codes:
            errors.append(f"Supplier contract references unknown raw material '{c.raw_material_code}'.")
        if problem.config.objective_strategy == ObjectiveStrategy.RISK and c.is_active and (
            c.reliability_score is None or c.on_time_rate is None
        ):
            errors.append(
                f"Risk minimization requires reliability and on-time data for supplier '{c.supplier_code}'."
            )
        if c.moq > c.max_daily_capacity and c.is_active:
            errors.append(
                f"Supplier '{c.supplier_code}' for '{c.raw_material_code}' has MOQ ({c.moq}) > daily capacity ({c.max_daily_capacity})."
            )

    active_contract_keys = [
        (contract.supplier_code, contract.raw_material_code)
        for contract in problem.supplier_contracts
        if contract.is_active
    ]
    if len(active_contract_keys) != len(set(active_contract_keys)):
        errors.append("Problem contains duplicate active supplier-material contracts.")

    for cap in problem.line_capabilities:
        if cap.line_code not in line_codes:
            errors.append(f"Line capability references unknown line '{cap.line_code}'.")
        if cap.product_code not in prod_codes:
            errors.append(f"Line capability references unknown product '{cap.product_code}'.")

    for z in problem.storage_zones:
        if z.warehouse_code not in wh_codes:
            errors.append(f"Storage zone '{z.code}' references unknown warehouse '{z.warehouse_code}'.")

    for o in problem.customer_orders:
        if o.product_code not in prod_codes:
            errors.append(f"Order '{o.order_code}' references unknown product '{o.product_code}'.")
        if o.due_period_index < 0:
            errors.append(f"Order '{o.order_code}' has a negative due period.")

    for batch in problem.inventory_batches:
        known_item = (
            batch.item_code in prod_codes
            if batch.item_type == "PRODUCT"
            else batch.item_code in mat_codes
        )
        if not known_item:
            errors.append(f"Inventory batch '{batch.batch_code}' references unknown item '{batch.item_code}'.")
        if batch.warehouse_code not in wh_codes:
            errors.append(
                f"Inventory batch '{batch.batch_code}' references unknown warehouse '{batch.warehouse_code}'."
            )

    for po in problem.in_transit_pos:
        if po.raw_material_code not in mat_codes:
            errors.append(f"In-transit PO '{po.po_code}' references unknown raw material '{po.raw_material_code}'.")

    for pcode in problem.config.minimum_ending_inventory_by_product:
        if pcode not in prod_codes:
            errors.append(f"Minimum inventory target references unknown product '{pcode}'.")
    if any(value < 0 for value in problem.config.minimum_ending_inventory_by_product.values()):
        errors.append("Minimum finished-goods inventory targets cannot be negative.")
    for rcode in problem.config.minimum_ending_inventory_by_material:
        if rcode not in mat_codes:
            errors.append(f"Minimum inventory target references unknown raw material '{rcode}'.")
    if any(value < 0 for value in problem.config.minimum_ending_inventory_by_material.values()):
        errors.append("Minimum raw-material inventory targets cannot be negative.")

    return errors


def validate_solution(
    problem: OptimizationProblemInput,
    solution: OptimizationSolutionOutput,
    tol: float = 1e-4,
) -> ValidationReport:
    """Reconstruct hard-flow, capacity, budget, deadline, and objective checks from serialized output."""
    if solution.status not in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
        return ValidationReport(
            is_valid=False,
            violations=[f"Solution status is {solution.status.value}; cannot validate feasibility."],
            max_constraint_residual=0.0,
        )

    violations: list[str] = []
    max_res = 0.0
    H = problem.config.horizon_days

    def record(message: str, residual: float = 0.0) -> None:
        nonlocal max_res
        violations.append(message)
        max_res = max(max_res, abs(residual))

    def check_equal(label: str, actual: float, expected: float, tolerance: float = tol) -> None:
        diff = abs(actual - expected)
        if diff > tolerance:
            record(f"{label}: actual={actual:.4f}, expected={expected:.4f}", diff)

    def check_finite(label: str, value: float) -> None:
        if not math.isfinite(value):
            record(f"{label} is not finite.")

    contracts = {
        (c.supplier_code, c.raw_material_code): c
        for c in problem.supplier_contracts
        if c.is_active
    }
    prod_map = {p.code: p for p in problem.products}
    mat_map = {m.code: m for m in problem.raw_materials}
    lines = {l.code: l for l in problem.production_lines}
    caps = {(c.line_code, c.product_code): c for c in problem.line_capabilities}
    warehouses = {w.code: w for w in problem.warehouses}
    orders = {o.order_code: o for o in problem.customer_orders}
    supplier_totals: dict[tuple[str, str, int], float] = defaultdict(float)
    expected_receipts: dict[tuple[str, int], float] = defaultdict(float)
    total_spend = 0.0

    for purchase in solution.procurement_plan:
        for label, value in (
            ("Procurement quantity", purchase.quantity),
            ("Procurement total cost", purchase.total_cost),
        ):
            check_finite(label, value)
        contract = contracts.get((purchase.supplier_code, purchase.raw_material_code))
        if contract is None:
            record(
                f"Procurement uses inactive or unknown contract "
                f"({purchase.supplier_code}, {purchase.raw_material_code})."
            )
            continue
        if not 0 <= purchase.order_period_index < H:
            record(f"Procurement order period {purchase.order_period_index} is outside the horizon.")
            continue
        check_equal(
            f"Procurement arrival period for {purchase.supplier_code}/{purchase.raw_material_code}",
            purchase.arrival_period_index,
            purchase.order_period_index + contract.lead_time_days,
        )
        supplier_totals[
            (purchase.supplier_code, purchase.raw_material_code, purchase.order_period_index)
        ] += purchase.quantity
        expected_cost = purchase.quantity * contract.unit_price
        check_equal(
            f"Procurement line cost for {purchase.supplier_code}/{purchase.raw_material_code}",
            purchase.total_cost,
            expected_cost,
            max(tol, 0.02),
        )
        total_spend += expected_cost
        if 0 <= purchase.arrival_period_index < H:
            expected_receipts[(purchase.raw_material_code, purchase.arrival_period_index)] += purchase.quantity

    if total_spend > problem.config.purchasing_budget + tol:
        record(
            f"Purchasing budget exceeded: spend={total_spend:.2f} > "
            f"budget={problem.config.purchasing_budget:.2f}",
            total_spend - problem.config.purchasing_budget,
        )
    for (supplier_code, material_code, period), quantity in supplier_totals.items():
        contract = contracts[(supplier_code, material_code)]
        if quantity > tol and quantity + tol < contract.moq:
            record(f"MOQ violated for ({supplier_code}, {material_code}) at period {period}.", contract.moq - quantity)
        if quantity > contract.max_daily_capacity + tol:
            record(
                f"Supplier daily capacity exceeded for ({supplier_code}, {material_code}) at period {period}.",
                quantity - contract.max_daily_capacity,
            )

    initial_fg: dict[tuple[str, str], float] = defaultdict(float)
    initial_rm: dict[tuple[str, str], float] = defaultdict(float)
    expiring_fg: dict[tuple[str, str, int], float] = defaultdict(float)
    expiring_rm: dict[tuple[str, str, int], float] = defaultdict(float)
    for batch in problem.inventory_batches:
        if batch.status != "AVAILABLE" or batch.quantity <= 0:
            continue
        if problem.config.constraints.enforce_expiration and batch.days_until_expiry < 0:
            continue
        key = (batch.item_code, batch.warehouse_code)
        if batch.item_type == "PRODUCT":
            initial_fg[key] += batch.quantity
            if problem.config.constraints.enforce_expiration and batch.days_until_expiry < H:
                expiring_fg[(batch.item_code, batch.warehouse_code, batch.days_until_expiry)] += batch.quantity
        else:
            initial_rm[key] += batch.quantity
            if problem.config.constraints.enforce_expiration and batch.days_until_expiry < H:
                expiring_rm[(batch.item_code, batch.warehouse_code, batch.days_until_expiry)] += batch.quantity

    for po in problem.in_transit_pos:
        if 0 <= po.arrival_period_index < H:
            expected_receipts[(po.raw_material_code, po.arrival_period_index)] += po.quantity

    production_by_pt: dict[tuple[str, int], float] = defaultdict(float)
    production_by_lt: dict[tuple[str, int], float] = defaultdict(float)
    hours_by_lt: dict[tuple[str, int], float] = defaultdict(float)
    for item in solution.production_plan:
        check_finite("Production quantity", item.quantity)
        if item.quantity < -tol or not 0 <= item.period_index < H:
            record(f"Production assignment for {item.product_code} has invalid quantity or period.")
            continue
        line = lines.get(item.line_code)
        cap = caps.get((item.line_code, item.product_code))
        if line is None or not line.is_active or cap is None:
            record(f"Incompatible or inactive line assignment: {item.line_code} -> {item.product_code}.")
            continue
        hours = item.quantity / cap.production_rate_per_hour
        hours_by_lt[(item.line_code, item.period_index)] += hours
        production_by_lt[(item.line_code, item.period_index)] += item.quantity
        production_by_pt[(item.product_code, item.period_index)] += item.quantity
        check_equal(
            f"Reported production hours for {item.line_code}/{item.product_code}",
            item.hours_used,
            hours,
            max(tol, 0.01),
        )
        check_equal(
            f"Reported production cost for {item.line_code}/{item.product_code}",
            item.production_cost,
            item.quantity * cap.production_cost_per_unit,
            max(tol, 0.02),
        )

    utilization = {(row.line_code, row.period_index): row for row in solution.line_utilization}
    for key in set(hours_by_lt) | set(utilization):
        used_hours = hours_by_lt.get(key, 0.0)
        line_code, period = key
        line = lines.get(line_code)
        if line is None or not 0 <= period < H:
            record(f"Line utilization references invalid line or period {key}.")
            continue
        row = utilization.get(key)
        overtime = row.overtime_hours_used if row else 0.0
        if overtime < -tol or overtime > (
            line.max_overtime_hours_per_day if problem.config.constraints.allow_overtime else 0.0
        ) + tol:
            record(f"Overtime bound violated for line {line_code} at period {period}.")
        check_equal(f"Reported total hours for line {line_code} at period {period}", row.total_hours_used if row else 0.0, used_hours, max(tol, 0.01))
        if used_hours > line.regular_hours_per_day + overtime + tol:
            record(
                f"Line {line_code} capacity exceeded at period {period}: "
                f"{used_hours:.2f}h > {line.regular_hours_per_day + overtime:.2f}h",
                used_hours - line.regular_hours_per_day - overtime,
            )

    shipments_by_owt: dict[tuple[str, str, int], float] = defaultdict(float)
    shipped_by_order: dict[str, float] = defaultdict(float)
    for shipment in solution.order_shipments:
        check_finite("Order shipment quantity", shipment.quantity)
        order = orders.get(shipment.order_code)
        if order is None or order.product_code != shipment.product_code:
            record(f"Shipment references an unknown or mismatched order '{shipment.order_code}'.")
            continue
        if shipment.warehouse_code not in warehouses or not 0 <= shipment.period_index < H or shipment.quantity < -tol:
            record(f"Shipment for order '{shipment.order_code}' has invalid warehouse, period, or quantity.")
            continue
        if problem.config.constraints.enforce_order_deadlines and shipment.period_index > order.due_period_index:
            record(f"Order '{shipment.order_code}' ships after its due period.")
        shipments_by_owt[(shipment.product_code, shipment.warehouse_code, shipment.period_index)] += shipment.quantity
        shipped_by_order[shipment.order_code] += shipment.quantity

    # Each order must have exactly one aggregate allocation matching its period-level shipments.
    allocations = {allocation.order_code: allocation for allocation in solution.order_allocations}
    if set(allocations) != set(orders):
        record("Order allocations do not contain exactly one entry for every input order.")
    for alloc in solution.order_allocations:
        o = orders.get(alloc.order_code)
        if o is None:
            record(f"Order allocation references unknown order '{alloc.order_code}'.")
            continue
        diff = abs((alloc.allocated_quantity + alloc.unfulfilled_quantity) - o.quantity)
        if diff > tol:
            record(f"Order {o.order_code} balance mismatch.", diff)
        check_equal(
            f"Order {o.order_code} allocation versus shipments",
            alloc.allocated_quantity,
            shipped_by_order[o.order_code],
        )
        if alloc.allocated_quantity < -tol or alloc.unfulfilled_quantity < -tol:
            record(f"Order {o.order_code} has negative fulfilled or unfulfilled quantity.")
        if not o.allow_partial and alloc.unfulfilled_quantity > tol:
            record(f"Non-partial order {o.order_code} has unfulfilled quantity.", alloc.unfulfilled_quantity)

    shipped_by_pt: dict[tuple[str, int], float] = defaultdict(float)
    for (pcode, _warehouse, period), quantity in shipments_by_owt.items():
        shipped_by_pt[(pcode, period)] += quantity
    production_flow: dict[tuple[str, str, int], object] = {
        (flow.product_code, flow.warehouse_code, flow.period_index): flow
        for flow in solution.finished_goods_flows
    }
    initial_fg_remaining = dict(initial_fg)
    expiration_by_pwt: dict[tuple[str, str, int], float] = defaultdict(float)

    for flow in solution.finished_goods_flows:
        key = (flow.product_code, flow.warehouse_code, flow.period_index)
        pcode, warehouse_code, period = key
        if pcode not in prod_map or warehouse_code not in warehouses or not 0 <= period < H:
            record(f"Finished-goods flow references invalid product, warehouse, or period: {key}.")
            continue
        for value in (flow.produced_quantity, flow.shipped_quantity, flow.ending_quantity, flow.expired_quantity):
            check_finite("Finished-goods flow quantity", value)
            if value < -tol:
                record(f"Finished-goods flow has a negative quantity: {key}.", -value)
        check_equal(
            f"Finished-goods shipments for {key}",
            flow.shipped_quantity,
            shipments_by_owt[key],
        )
        check_equal(
            f"Finished-goods production for {key}",
            flow.produced_quantity,
            sum(
                item.quantity
                for item in solution.production_plan
                if item.product_code == pcode and item.period_index == period
            )
                * (
                    flow.produced_quantity
                    / production_by_pt[(pcode, period)]
                    if production_by_pt[(pcode, period)] > tol
                    else 0.0
                ),
        )
        initial = initial_fg.get((pcode, warehouse_code), 0.0) if period == 0 else (
            next(
                (
                    prior.ending_quantity
                    for prior in solution.finished_goods_flows
                    if prior.product_code == pcode
                    and prior.warehouse_code == warehouse_code
                    and prior.period_index == period - 1
                ),
                0.0,
            )
        )
        check_equal(
            f"Finished-goods balance for {key}",
            flow.ending_quantity,
            initial + flow.produced_quantity - flow.shipped_quantity - flow.expired_quantity,
        )
        expiration_by_pwt[(pcode, warehouse_code, period)] = flow.expired_quantity
        initial_fg_remaining[(pcode, warehouse_code)] = max(
            0.0, initial_fg_remaining.get((pcode, warehouse_code), 0.0) - flow.expired_quantity
        )

    for (pcode, period), quantity in production_by_pt.items():
        produced_in_flows = sum(
            flow.produced_quantity
            for flow in solution.finished_goods_flows
            if flow.product_code == pcode and flow.period_index == period
        )
        check_equal(f"Production placement for {pcode} at period {period}", produced_in_flows, quantity)

    for key, quantity in expiration_by_pwt.items():
        allowed = expiring_fg.get(key, 0.0)
        if quantity > allowed + tol:
            record(f"Finished-goods expiration exceeds the eligible initial lot quantity at {key}.", quantity - allowed)

    bom = {(row.product_code, row.raw_material_code): row.quantity_per_unit for row in problem.bom_items}
    expected_consumption: dict[tuple[str, int], float] = defaultdict(float)
    for (pcode, period), produced in production_by_pt.items():
        for (bom_product, rcode), quantity_per_unit in bom.items():
            if bom_product == pcode:
                expected_consumption[(rcode, period)] += produced * quantity_per_unit

    material_flows: dict[tuple[str, str, int], MaterialFlowItem] = {}
    actual_receipts: dict[tuple[str, int], float] = defaultdict(float)
    actual_consumption: dict[tuple[str, int], float] = defaultdict(float)
    expiration_by_rwt: dict[tuple[str, str, int], float] = defaultdict(float)
    for flow in solution.material_flows:
        key = (flow.raw_material_code, flow.warehouse_code, flow.period_index)
        if flow.raw_material_code not in mat_map or flow.warehouse_code not in warehouses or not 0 <= flow.period_index < H:
            record(f"Raw-material flow references invalid material, warehouse, or period: {key}.")
            continue
        material_flows[key] = flow
        for value in (flow.received_quantity, flow.consumed_quantity, flow.ending_quantity, flow.expired_quantity):
            check_finite("Raw-material flow quantity", value)
            if value < -tol:
                record(f"Raw-material flow has a negative quantity: {key}.", -value)
        actual_receipts[(flow.raw_material_code, flow.period_index)] += flow.received_quantity
        actual_consumption[(flow.raw_material_code, flow.period_index)] += flow.consumed_quantity
        expiration_by_rwt[key] = flow.expired_quantity
        initial = initial_rm.get((flow.raw_material_code, flow.warehouse_code), 0.0) if flow.period_index == 0 else (
            material_flows.get((flow.raw_material_code, flow.warehouse_code, flow.period_index - 1)).ending_quantity
            if material_flows.get((flow.raw_material_code, flow.warehouse_code, flow.period_index - 1))
            else 0.0
        )
        check_equal(
            f"Raw-material balance for {key}",
            flow.ending_quantity,
            initial + flow.received_quantity - flow.consumed_quantity - flow.expired_quantity,
        )

    # Re-check all material balances after indexing flows, independent of flow ordering.
    for rcode in mat_map:
        for warehouse_code in warehouses:
            for period in range(H):
                flow = material_flows.get((rcode, warehouse_code, period))
                if flow is None:
                    ending = 0.0
                    received = consumed = expired = 0.0
                else:
                    ending = flow.ending_quantity
                    received = flow.received_quantity
                    consumed = flow.consumed_quantity
                    expired = flow.expired_quantity
                previous = (
                    initial_rm.get((rcode, warehouse_code), 0.0)
                    if period == 0
                    else (
                        material_flows.get((rcode, warehouse_code, period - 1)).ending_quantity
                        if material_flows.get((rcode, warehouse_code, period - 1))
                        else 0.0
                    )
                )
                check_equal(
                    f"Raw-material balance for {rcode}/{warehouse_code} at period {period}",
                    ending,
                    previous + received - consumed - expired,
                )
    for rcode in mat_map:
        for period in range(H):
            check_equal(
                f"Raw-material receipts for {rcode} at period {period}",
                actual_receipts[(rcode, period)],
                expected_receipts[(rcode, period)],
            )
            check_equal(
                f"BOM consumption for {rcode} at period {period}",
                actual_consumption[(rcode, period)],
                expected_consumption[(rcode, period)],
            )
    for key, quantity in expiration_by_rwt.items():
        allowed = expiring_rm.get(key, 0.0)
        if quantity > allowed + tol:
            record(f"Raw-material expiration exceeds the eligible initial lot quantity at {key}.", quantity - allowed)

    # Compare each flow inventory with the serialized trajectory to catch inconsistent output.
    trajectory = {
        (item.item_type, item.item_code, item.warehouse_code, item.period_index): item
        for item in solution.inventory_trajectory
    }
    zone_cap: dict[tuple[str, str], float] = defaultdict(float)
    for z in problem.storage_zones:
        zone_cap[(z.warehouse_code, z.storage_condition)] += z.capacity_volume

    vol_used: dict[tuple[str, str, int], float] = defaultdict(float)
    for flow in solution.finished_goods_flows:
        key = ("PRODUCT", flow.product_code, flow.warehouse_code, flow.period_index)
        inv = trajectory.get(key)
        check_equal(
            f"Finished-goods trajectory for {key}",
            inv.ending_quantity if inv else 0.0,
            flow.ending_quantity,
        )
        check_equal(
            f"Finished-goods expiry trajectory for {key}",
            inv.expired_quantity if inv else 0.0,
            flow.expired_quantity,
        )
    for flow in solution.material_flows:
        key = ("RAW_MATERIAL", flow.raw_material_code, flow.warehouse_code, flow.period_index)
        inv = trajectory.get(key)
        check_equal(
            f"Raw-material trajectory for {key}",
            inv.ending_quantity if inv else 0.0,
            flow.ending_quantity,
        )
        check_equal(
            f"Raw-material expiry trajectory for {key}",
            inv.expired_quantity if inv else 0.0,
            flow.expired_quantity,
        )

    for inv in solution.inventory_trajectory:
        if inv.item_type == "PRODUCT":
            item = prod_map.get(inv.item_code)
        else:
            item = mat_map.get(inv.item_code)
        if item is None or inv.warehouse_code not in warehouses or not 0 <= inv.period_index < H:
            record(f"Inventory trajectory references invalid item, warehouse, or period: {inv.item_code}.")
            continue
        if inv.ending_quantity < -tol:
            record(f"Negative inventory for {inv.item_code} at {inv.warehouse_code} t={inv.period_index}.", -inv.ending_quantity)
        if inv.ending_quantity <= tol:
            continue
        if problem.config.constraints.enforce_storage_conditions:
            if zone_cap.get((inv.warehouse_code, item.storage_condition), 0.0) <= tol:
                record(
                    f"Storage condition violation: {inv.item_code} ({item.storage_condition}) in {inv.warehouse_code}"
                )
        vol_used[(inv.warehouse_code, item.storage_condition, inv.period_index)] += (
            inv.ending_quantity * item.volume_per_unit
        )

    if problem.config.constraints.enforce_warehouse_capacity:
        for (wcode, cond, t), used in vol_used.items():
            cap = zone_cap.get((wcode, cond), 0.0)
            if used > cap + tol:
                record(f"Warehouse {wcode} {cond} capacity exceeded at t={t}: {used:.2f} > {cap:.2f}", used - cap)

    for pcode, minimum in problem.config.minimum_ending_inventory_by_product.items():
        ending = sum(
            flow.ending_quantity
            for flow in solution.finished_goods_flows
            if flow.product_code == pcode and flow.period_index == H - 1
        )
        if ending + tol < minimum:
            record(f"Minimum ending inventory for product {pcode} was not met.", minimum - ending)
    for rcode, minimum in problem.config.minimum_ending_inventory_by_material.items():
        ending = sum(
            flow.ending_quantity
            for flow in solution.material_flows
            if flow.raw_material_code == rcode and flow.period_index == H - 1
        )
        if ending + tol < minimum:
            record(f"Minimum ending inventory for material {rcode} was not met.", minimum - ending)

    total_demand = sum(order.quantity for order in orders.values())
    total_unfulfilled = sum(item.unfulfilled_quantity for item in solution.order_allocations)
    if problem.config.minimum_service_level_pct is not None:
        maximum_unfulfilled = total_demand * (1.0 - problem.config.minimum_service_level_pct / 100.0)
        if total_unfulfilled > maximum_unfulfilled + tol:
            record("Minimum service-level constraint was not met.", total_unfulfilled - maximum_unfulfilled)
    expected_service = (
        (total_demand - total_unfulfilled) / total_demand * 100.0
        if total_demand > 0
        else 100.0
    )
    check_equal("Reported service level", solution.kpis.service_level_pct, expected_service, max(tol, 0.02))

    # Verify the reported monetary breakdown and objective use the selected unit.
    reported_costs = solution.cost_breakdown
    expected_total_cost = (
        reported_costs.procurement_cost
        + reported_costs.production_cost
        + reported_costs.setup_cost
        + reported_costs.overtime_cost
        + reported_costs.holding_cost
        + reported_costs.waste_cost
        + reported_costs.transport_cost
        + reported_costs.backorder_penalty
    )
    check_equal("Reported total cost", reported_costs.total_cost, expected_total_cost, max(tol, 0.02))
    expected_objective: float | None
    strategy = problem.config.objective_strategy
    if strategy == ObjectiveStrategy.WEIGHTED:
        weights = problem.config.objective_weights
        expected_objective = (
            weights.cost_weight
            * (
                reported_costs.procurement_cost
                + reported_costs.production_cost
                + reported_costs.setup_cost
                + reported_costs.overtime_cost
                + reported_costs.holding_cost
                + reported_costs.transport_cost
            )
            + weights.waste_weight * reported_costs.waste_cost
            + weights.service_weight * reported_costs.backorder_penalty
        )
    elif strategy == ObjectiveStrategy.COST:
        expected_objective = expected_total_cost
    elif strategy == ObjectiveStrategy.FULFILLMENT:
        expected_objective = total_unfulfilled
    elif strategy == ObjectiveStrategy.INVENTORY:
        expected_objective = reported_costs.holding_cost
    else:
        expected_objective = solution.kpis.supplier_disruption_exposure

    if expected_objective is None or solution.objective_value is None:
        record("Objective value or its authoritative metric is missing.")
    else:
        check_equal(
            f"{strategy.value} objective value",
            solution.objective_value,
            expected_objective,
            max(tol, 0.02),
        )

    return ValidationReport(
        is_valid=len(violations) == 0,
        violations=violations,
        max_constraint_residual=round(max_res, 6),
    )
