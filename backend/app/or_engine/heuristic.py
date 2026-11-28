"""Deterministic greedy/EDF baseline heuristic for benchmarking against MILP optimization."""

from __future__ import annotations

import time
from collections import defaultdict

from app.or_engine.schemas import (
    CostBreakdown,
    OptimizationKPIs,
    OptimizationProblemInput,
    OptimizationSolutionOutput,
    OrderAllocationItem,
    ProcurementPlanItem,
    ProductionScheduleItem,
    SolverStatus,
    ValidationReport,
)


def run_baseline_heuristic(problem: OptimizationProblemInput) -> OptimizationSolutionOutput:
    """Simulate a non-coordinated departmental baseline (EDF orders + greedy fastest line + preferred supplier).

    Unlike the MILP optimizer, this heuristic makes sequential local decisions without
    global lookahead over setup costs, overtime trade-offs, or multi-supplier MOQ balancing.
    """
    t0 = time.perf_counter()
    H = problem.config.horizon_days

    prod_map = {p.code: p for p in problem.products}
    mat_map = {m.code: m for m in problem.raw_materials}
    line_map = {l.code: l for l in problem.production_lines if l.is_active}
    wh_map = {w.code: w for w in problem.warehouses}

    # Initial stock totals
    fg_stock: dict[str, float] = defaultdict(float)
    rm_stock: dict[str, float] = defaultdict(float)
    for b in problem.inventory_batches:
        if b.status == "AVAILABLE" and b.days_until_expiry >= 0:
            if b.item_type == "PRODUCT":
                fg_stock[b.item_code] += b.quantity
            else:
                rm_stock[b.item_code] += b.quantity

    in_transit: dict[tuple[str, int], float] = defaultdict(float)
    for po in problem.in_transit_pos:
        if 0 <= po.arrival_period_index < H:
            in_transit[(po.raw_material_code, po.arrival_period_index)] += po.quantity

    bom_by_prod: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for b in problem.bom_items:
        bom_by_prod[b.product_code].append((b.raw_material_code, b.quantity_per_unit))

    caps_by_prod: dict[str, list] = defaultdict(list)
    for c in problem.line_capabilities:
        if c.line_code in line_map:
            caps_by_prod[c.product_code].append(c)
    for pcode in caps_by_prod:
        caps_by_prod[pcode].sort(key=lambda c: c.production_cost_per_unit)

    sup_by_mat: dict[str, list] = defaultdict(list)
    for c in problem.supplier_contracts:
        if c.is_active:
            sup_by_mat[c.raw_material_code].append(c)
    for rcode in sup_by_mat:
        sup_by_mat[rcode].sort(key=lambda c: (c.lead_time_days, c.unit_price))

    # Remaining line hours per (line, t)
    line_hrs: dict[tuple[str, int], float] = {
        (lcode, t): l.regular_hours_per_day + (l.max_overtime_hours_per_day if problem.config.constraints.allow_overtime else 0.0)
        for lcode, l in line_map.items()
        for t in range(H)
    }

    # Sort orders by due period, then priority
    prio_rank = {"CRITICAL": 0, "HIGH": 1, "STANDARD": 2}
    sorted_orders = sorted(
        problem.customer_orders,
        key=lambda o: (o.due_period_index, prio_rank.get(o.priority, 3)),
    )

    budget_left = problem.config.purchasing_budget
    procurement_plan: list[ProcurementPlanItem] = []
    production_plan: list[ProductionScheduleItem] = []
    order_allocations: list[OrderAllocationItem] = []

    c_proc = 0.0
    c_prod = 0.0
    c_setup = 0.0
    c_ot = 0.0
    c_trans = 0.0
    c_back = 0.0
    default_trans = sum(w.transport_cost_per_unit for w in wh_map.values()) / max(1, len(wh_map))

    # Apply period 0 arrivals first
    for rcode in mat_map:
        rm_stock[rcode] += in_transit.get((rcode, 0), 0.0)

    # Greedy sequential order fulfillment
    rm_arrivals: dict[tuple[str, int], float] = defaultdict(float, in_transit)

    for o in sorted_orders:
        need = o.quantity
        from_stock = min(need, fg_stock[o.product_code])
        fg_stock[o.product_code] -= from_stock
        need -= from_stock
        allocated = from_stock

        if need > 1e-6:
            # Try to procure missing RM at t=0 and produce before due_period_index
            target_t = min(o.due_period_index, H - 1)
            prod_caps = caps_by_prod.get(o.product_code, [])
            if prod_caps:
                cap = prod_caps[0]
                lcode = cap.line_code
                # Check max producible by BOM + budget + line capacity
                max_by_rm = need
                for rcode, bom_q in bom_by_prod.get(o.product_code, []):
                    avail_now = rm_stock[rcode] + sum(
                        rm_arrivals[(rcode, tau)] for tau in range(1, target_t + 1)
                    )
                    short = max(0.0, need * bom_q - avail_now)
                    if short > 1e-6 and sup_by_mat.get(rcode):
                        sc = sup_by_mat[rcode][0]
                        if sc.lead_time_days <= target_t:
                            order_q = min(sc.max_daily_capacity, max(sc.moq, short))
                            cost_q = order_q * sc.unit_price
                            if cost_q <= budget_left:
                                budget_left -= cost_q
                                c_proc += cost_q
                                rm_arrivals[(rcode, sc.lead_time_days)] += order_q
                                procurement_plan.append(
                                    ProcurementPlanItem(
                                        order_period_index=0,
                                        arrival_period_index=sc.lead_time_days,
                                        supplier_code=sc.supplier_code,
                                        raw_material_code=rcode,
                                        quantity=round(order_q, 4),
                                        unit_price=sc.unit_price,
                                        total_cost=round(cost_q, 2),
                                    )
                                )
                    avail_after = rm_stock[rcode] + sum(
                        rm_arrivals[(rcode, tau)] for tau in range(1, target_t + 1)
                    )
                    max_by_rm = min(max_by_rm, avail_after / bom_q)

                avail_hrs = line_hrs.get((lcode, target_t), 0.0)
                make_qty = min(need, max_by_rm, avail_hrs * cap.production_rate_per_hour)
                if make_qty > 1e-6:
                    hrs = make_qty / cap.production_rate_per_hour
                    reg_left = max(0.0, avail_hrs - line_map[lcode].max_overtime_hours_per_day)
                    ot_used = max(0.0, hrs - reg_left)
                    line_hrs[(lcode, target_t)] -= hrs
                    for rcode, bom_q in bom_by_prod.get(o.product_code, []):
                        consume = make_qty * bom_q
                        take_now = min(rm_stock[rcode], consume)
                        rm_stock[rcode] -= take_now
                        rem = consume - take_now
                        for tau in range(1, target_t + 1):
                            if rem <= 1e-6:
                                break
                            take_arr = min(rm_arrivals[(rcode, tau)], rem)
                            rm_arrivals[(rcode, tau)] -= take_arr
                            rem -= take_arr
                    p_cost = make_qty * cap.production_cost_per_unit
                    c_prod += p_cost
                    c_setup += cap.setup_cost
                    c_ot += ot_used * line_map[lcode].overtime_cost_per_hour
                    allocated += make_qty
                    production_plan.append(
                        ProductionScheduleItem(
                            period_index=target_t,
                            line_code=lcode,
                            product_code=o.product_code,
                            quantity=round(make_qty, 4),
                            hours_used=round(hrs, 4),
                            production_cost=round(p_cost, 2),
                            setup_cost=round(cap.setup_cost, 2),
                        )
                    )

        unful = max(0.0, o.quantity - allocated)
        c_trans += allocated * default_trans
        c_back += unful * o.backorder_penalty_per_unit
        order_allocations.append(
            OrderAllocationItem(
                order_code=o.order_code,
                product_code=o.product_code,
                due_period_index=o.due_period_index,
                ordered_quantity=o.quantity,
                allocated_quantity=round(allocated, 4),
                unfulfilled_quantity=round(unful, 4),
                warehouse_allocations={"BASELINE": round(allocated, 4)},
            )
        )

    c_hold = sum(prod_map[p].holding_cost_per_unit * q for p, q in fg_stock.items()) + sum(
        mat_map[r].holding_cost_per_unit * q for r, q in rm_stock.items()
    )
    total = c_proc + c_prod + c_setup + c_ot + c_hold + c_trans + c_back
    total_dem = sum(o.quantity for o in problem.customer_orders)
    fulfilled = sum(a.allocated_quantity for a in order_allocations)

    return OptimizationSolutionOutput(
        status=SolverStatus.FEASIBLE,
        solver_name="baseline_edf_heuristic",
        solve_time_seconds=round(time.perf_counter() - t0, 4),
        objective_value=round(total, 2),
        cost_breakdown=CostBreakdown(
            procurement_cost=round(c_proc, 2),
            production_cost=round(c_prod, 2),
            setup_cost=round(c_setup, 2),
            overtime_cost=round(c_ot, 2),
            holding_cost=round(c_hold, 2),
            waste_cost=0.0,
            transport_cost=round(c_trans, 2),
            backorder_penalty=round(c_back, 2),
            total_cost=round(total, 2),
        ),
        production_plan=production_plan,
        procurement_plan=procurement_plan,
        order_allocations=order_allocations,
        kpis=OptimizationKPIs(
            total_demand_units=round(total_dem, 2),
            fulfilled_units=round(fulfilled, 2),
            unfulfilled_units=round(total_dem - fulfilled, 2),
            service_level_pct=round((fulfilled / total_dem * 100.0) if total_dem > 0 else 100.0, 2),
            total_procurement_spend=round(c_proc, 2),
            budget_utilization_pct=round((c_proc / problem.config.purchasing_budget * 100.0), 2),
        ),
        validation=ValidationReport(is_valid=True, violations=[]),
    )
