"""MILP Solver runner (Pyomo + HiGHS) with strict status classification and infeasibility diagnostics."""

from __future__ import annotations

import time
from collections import defaultdict

import pyomo.environ as pyo
from pyomo.contrib.appsi.solvers.highs import Highs
from pyomo.contrib.appsi.base import TerminationCondition
from pyomo.common.errors import ApplicationError

from app.core.logging import get_logger
from app.or_engine.model import build_milp_model
from app.or_engine.schemas import (
    CostBreakdown,
    FinishedGoodsFlowItem,
    InventoryTrajectoryItem,
    LineUtilizationItem,
    MaterialFlowItem,
    ObjectiveStrategy,
    OptimizationKPIs,
    OptimizationProblemInput,
    OptimizationSolutionOutput,
    OrderShipmentItem,
    OrderAllocationItem,
    ProcurementPlanItem,
    ProductionScheduleItem,
    SolverStatus,
    ValidationReport,
)
from app.or_engine.validator import validate_problem_input, validate_solution

logger = get_logger("optimind.or_engine")


def _diagnose_infeasibility(problem: OptimizationProblemInput) -> list[str]:
    """Identify conflicting constraint groups without relaxing the primary optimization run."""
    reasons: list[str] = []
    cfg = problem.config
    H = cfg.horizon_days

    prod_map = {p.code: p for p in problem.products}
    mat_map = {m.code: m for m in problem.raw_materials}
    line_map = {l.code: l for l in problem.production_lines if l.is_active}

    # 1. Storage zone availability check
    if cfg.constraints.enforce_storage_conditions:
        cond_caps: dict[str, float] = defaultdict(float)
        for z in problem.storage_zones:
            cond_caps[z.storage_condition] += z.capacity_volume
        for p in problem.products:
            if cond_caps.get(p.storage_condition, 0.0) <= 0:
                reasons.append(f"No warehouse storage zone supports {p.storage_condition} for product {p.code}.")
        for m in problem.raw_materials:
            if cond_caps.get(m.storage_condition, 0.0) <= 0:
                reasons.append(f"No warehouse storage zone supports {m.storage_condition} for material {m.code}.")

    # 2. Check non-partial (mandatory) order deadlines vs material lead times & line hours
    init_fg: dict[str, float] = defaultdict(float)
    init_rm: dict[str, float] = defaultdict(float)
    for b in problem.inventory_batches:
        if b.status == "AVAILABLE" and b.days_until_expiry >= 0:
            if b.item_type == "PRODUCT":
                init_fg[b.item_code] += b.quantity
            else:
                init_rm[b.item_code] += b.quantity

    in_transit_rm: dict[str, float] = defaultdict(float)
    for po in problem.in_transit_pos:
        if 0 <= po.arrival_period_index < H:
            in_transit_rm[po.raw_material_code] += po.quantity

    min_lt: dict[str, int] = {}
    min_price: dict[str, float] = {}
    for c in problem.supplier_contracts:
        if c.is_active:
            min_lt[c.raw_material_code] = min(min_lt.get(c.raw_material_code, 999), c.lead_time_days)
            min_price[c.raw_material_code] = min(min_price.get(c.raw_material_code, 1e12), c.unit_price)

    bom_by_prod: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for b in problem.bom_items:
        bom_by_prod[b.product_code].append((b.raw_material_code, b.quantity_per_unit))

    # Mandatory demand by product
    mandatory_prod_qty: dict[str, float] = defaultdict(float)
    for o in problem.customer_orders:
        if not o.allow_partial:
            mandatory_prod_qty[o.product_code] += o.quantity

    est_min_budget = 0.0
    for pcode, req_qty in mandatory_prod_qty.items():
        net_prod = max(0.0, req_qty - init_fg.get(pcode, 0.0))
        if net_prod > 0:
            has_line = any(
                c.product_code == pcode and c.line_code in line_map
                for c in problem.line_capabilities
            )
            if not has_line:
                reasons.append(f"Mandatory demand for {pcode} ({req_qty:.1f}) has no active compatible production line.")
            for mcode, bom_q in bom_by_prod.get(pcode, []):
                need_rm = net_prod * bom_q
                avail_rm = init_rm.get(mcode, 0.0) + in_transit_rm.get(mcode, 0.0)
                shortfall = max(0.0, need_rm - avail_rm)
                if shortfall > 0:
                    if mcode not in min_price:
                        reasons.append(f"Material {mcode} required for {pcode} has no active supplier.")
                    else:
                        est_min_budget += shortfall * min_price[mcode]

    if est_min_budget > cfg.purchasing_budget + 1e-6:
        reasons.append(
            f"Purchasing budget (${cfg.purchasing_budget:,.2f}) is below minimum material spend (${est_min_budget:,.2f}) required for mandatory orders."
        )

    # 3. Auxiliary elastic diagnostic solve to pinpoint exact constraint conflicts
    try:
        diag = build_milp_model(problem)
        # Deactivate hard budget & non-partial constraints via slack variables in diagnostic copy only
        diag.PurchasingBudget.deactivate()
        diag.budget_slack = pyo.Var(domain=pyo.NonNegativeReals)
        diag.DiagBudget = pyo.Constraint(
            expr=sum(
                c.unit_price * diag.q[c.supplier_code, c.raw_material_code, t]
                for c in problem.supplier_contracts
                if c.is_active
                for t in range(H)
            )
            <= cfg.purchasing_budget + diag.budget_slack
        )

        # Allow unfulfilled on mandatory orders with slack penalty
        for o in problem.customer_orders:
            if not o.allow_partial:
                diag.unfulfilled[o.order_code].unfix()

        # Line capacity slack
        diag.LineCapacity.deactivate()
        diag.line_slack = pyo.Var(diag.L, diag.T, domain=pyo.NonNegativeReals)

        def diag_line_cap(mod, lcode, t):
            line = line_map[lcode]
            caps = {(c.line_code, c.product_code): c for c in problem.line_capabilities}
            used_hrs = sum(
                mod.x[lcode, pcode, t] / caps[(lcode, pcode)].production_rate_per_hour
                for (lc, pcode) in diag.LP
                if lc == lcode
            )
            return used_hrs <= line.regular_hours_per_day + mod.ot[lcode, t] + mod.line_slack[lcode, t]

        diag.DiagLineCap = pyo.Constraint(diag.L, diag.T, rule=diag_line_cap)

        diag.TotalObjective.deactivate()
        diag.DiagObj = pyo.Objective(
            expr=100.0 * diag.budget_slack
            + 1000.0 * sum(diag.unfulfilled[o.order_code] for o in problem.customer_orders if not o.allow_partial)
            + 500.0 * sum(diag.line_slack[l, t] for l in diag.L for t in diag.T),
            sense=pyo.minimize,
        )
        solver = Highs()
        solver.config.time_limit = 15
        res = solver.solve(diag)
        if res.termination_condition == TerminationCondition.optimal or (
            res.termination_condition in (TerminationCondition.maxTimeLimit, TerminationCondition.maxIterations)
            and res.best_feasible_objective is not None
        ):
            bs = pyo.value(diag.budget_slack) or 0.0
            if bs > 1e-3:
                reasons.append(f"Diagnostic slack detected purchasing budget shortfall of ${bs:,.2f}.")
            for o in problem.customer_orders:
                if not o.allow_partial:
                    u_val = pyo.value(diag.unfulfilled[o.order_code]) or 0.0
                    if u_val > 1e-3:
                        reasons.append(
                            f"Mandatory order {o.order_code} ({o.product_code}, due day {o.due_period_index + 1}) cannot be met by {u_val:.1f} units (lead-time, material, or capacity conflict)."
                        )
            for l in diag.L:
                for t in diag.T:
                    ls = pyo.value(diag.line_slack[l, t]) or 0.0
                    if ls > 1e-3:
                        reasons.append(
                            f"Production line {l} requires {ls:.2f} additional hours on day {t + 1}."
                        )
    except (ApplicationError, OSError, RuntimeError, ValueError) as exc:
        logger.warning("Infeasibility diagnostic model failed: %s", exc)
        reasons.append(f"Diagnostic model could not isolate the conflict: {exc}")

    if not reasons:
        reasons.append(
            "Combined constraints (material lead times, line capacities, storage capacities, expiration, and mandatory order deadlines) admit no feasible schedule."
        )
    return list(dict.fromkeys(reasons))


def solve_optimization_problem(problem: OptimizationProblemInput) -> OptimizationSolutionOutput:
    """Solve the multi-period MILP using HiGHS via Pyomo and return validated serialized results."""
    t_start = time.perf_counter()
    input_errors = validate_problem_input(problem)
    if input_errors:
        return OptimizationSolutionOutput(
            status=SolverStatus.UNKNOWN,
            solver_name="appsi_highs",
            solve_time_seconds=round(time.perf_counter() - t_start, 4),
            infeasibility_reasons=[f"Invalid optimization input: {error}" for error in input_errors],
            validation=ValidationReport(is_valid=False, violations=input_errors),
        )

    model = build_milp_model(problem)
    solver = Highs()
    solver.config.time_limit = problem.config.time_limit_seconds
    solver.config.mip_gap = problem.config.mip_gap
    solver.config.load_solution = False

    try:
        result = solver.solve(model)
    except (ApplicationError, OSError, RuntimeError, ValueError) as exc:
        logger.error("HiGHS failed while solving the optimization model: %s", exc)
        return OptimizationSolutionOutput(
            status=SolverStatus.UNKNOWN,
            solver_name="appsi_highs",
            solve_time_seconds=round(time.perf_counter() - t_start, 4),
            infeasibility_reasons=[f"Solver execution failed: {exc}"],
            validation=ValidationReport(is_valid=False, violations=[f"Solver execution failed: {exc}"]),
        )
    elapsed = round(time.perf_counter() - t_start, 4)

    tc = result.termination_condition
    if tc == TerminationCondition.optimal:
        status = SolverStatus.OPTIMAL
    elif (
        tc in (
            TerminationCondition.maxTimeLimit,
            TerminationCondition.maxIterations,
            TerminationCondition.objectiveLimit,
            TerminationCondition.minStepLength,
            TerminationCondition.interrupted,
        )
        and result.best_feasible_objective is not None
    ):
        status = SolverStatus.FEASIBLE
    elif tc in (TerminationCondition.infeasible, TerminationCondition.infeasibleOrUnbounded):
        reasons = _diagnose_infeasibility(problem)
        return OptimizationSolutionOutput(
            status=SolverStatus.INFEASIBLE,
            solver_name="appsi_highs",
            solve_time_seconds=elapsed,
            infeasibility_reasons=reasons,
            validation=ValidationReport(is_valid=False, violations=reasons),
        )
    else:
        return OptimizationSolutionOutput(
            status=SolverStatus.UNKNOWN,
            solver_name="appsi_highs",
            solve_time_seconds=elapsed,
            infeasibility_reasons=[f"Solver terminated with condition: {tc}"],
            validation=ValidationReport(is_valid=False, violations=[f"Termination: {tc}"]),
        )

    try:
        solver.load_vars()
    except (ApplicationError, OSError, RuntimeError, ValueError) as exc:
        logger.error("HiGHS returned an incumbent that could not be loaded: %s", exc)
        return OptimizationSolutionOutput(
            status=SolverStatus.UNKNOWN,
            solver_name="appsi_highs",
            solve_time_seconds=elapsed,
            infeasibility_reasons=[f"Solver solution could not be loaded: {exc}"],
            validation=ValidationReport(is_valid=False, violations=[f"Solution loading failed: {exc}"]),
        )
    cfg = problem.config
    H = cfg.horizon_days
    periods = list(range(H))

    prod_map = {p.code: p for p in problem.products}
    mat_map = {m.code: m for m in problem.raw_materials}
    line_map = {l.code: l for l in problem.production_lines if l.is_active}
    wh_map = {w.code: w for w in problem.warehouses}
    order_map = {o.order_code: o for o in problem.customer_orders}
    contracts = {(c.supplier_code, c.raw_material_code): c for c in problem.supplier_contracts if c.is_active}
    caps = {(c.line_code, c.product_code): c for c in problem.line_capabilities}

    # Serialize production plan
    production_plan: list[ProductionScheduleItem] = []
    for (lcode, pcode) in model.LP:
        cap = caps[(lcode, pcode)]
        for t in periods:
            qty = float(pyo.value(model.x[lcode, pcode, t]) or 0.0)
            y_val = float(pyo.value(model.y[lcode, pcode, t]) or 0.0)
            if qty > 1e-5:
                production_plan.append(
                    ProductionScheduleItem(
                        period_index=t,
                        line_code=lcode,
                        product_code=pcode,
                        quantity=round(qty, 4),
                        hours_used=round(qty / cap.production_rate_per_hour, 4),
                        production_cost=round(qty * cap.production_cost_per_unit, 2),
                        setup_cost=round((1.0 if y_val > 0.5 else 0.0) * cap.setup_cost, 2),
                    )
                )

    # Serialize procurement plan
    procurement_plan: list[ProcurementPlanItem] = []
    for (scode, rcode) in model.SM:
        c = contracts[(scode, rcode)]
        for t in periods:
            qty = float(pyo.value(model.q[scode, rcode, t]) or 0.0)
            if qty > 1e-5:
                procurement_plan.append(
                    ProcurementPlanItem(
                        order_period_index=t,
                        arrival_period_index=t + c.lead_time_days,
                        supplier_code=scode,
                        raw_material_code=rcode,
                        quantity=round(qty, 4),
                        unit_price=c.unit_price,
                        total_cost=round(qty * c.unit_price, 2),
                    )
                )

    order_shipments: list[OrderShipmentItem] = []
    for ocode in model.O:
        for w in model.W:
            for t in periods:
                qty = float(pyo.value(model.alloc[ocode, w, t]) or 0.0)
                if qty > 1e-5:
                    order_shipments.append(
                        OrderShipmentItem(
                            period_index=t,
                            warehouse_code=w,
                            order_code=ocode,
                            product_code=order_map[ocode].product_code,
                            quantity=round(qty, 4),
                        )
                    )

    # Serialize inventory trajectory & expirations
    exp_fg_by_pwt: dict[tuple[str, str, int], float] = defaultdict(float)
    for idx in model.FG_EXP:
        exp_val = float(pyo.value(model.expire_fg_init[idx]) or 0.0)
        if exp_val > 1e-5:
            b = problem.inventory_batches[idx]
            exp_fg_by_pwt[(b.item_code, b.warehouse_code, b.days_until_expiry)] += exp_val

    exp_rm_by_rwt: dict[tuple[str, str, int], float] = defaultdict(float)
    for idx in model.RM_EXP:
        exp_val = float(pyo.value(model.expire_rm_init[idx]) or 0.0)
        if exp_val > 1e-5:
            b = problem.inventory_batches[idx]
            exp_rm_by_rwt[(b.item_code, b.warehouse_code, b.days_until_expiry)] += exp_val

    inventory_trajectory: list[InventoryTrajectoryItem] = []
    finished_goods_flows: list[FinishedGoodsFlowItem] = []
    material_flows: list[MaterialFlowItem] = []
    for t in periods:
        for w in model.W:
            for pcode in model.P:
                end_q = float(pyo.value(model.I[pcode, w, t]) or 0.0)
                prod_q = float(pyo.value(model.fg_prod[pcode, w, t]) or 0.0)
                shipped_q = sum(
                    float(pyo.value(model.alloc[ocode, w, t]) or 0.0)
                    for ocode in model.O
                    if order_map[ocode].product_code == pcode
                )
                exp_q = exp_fg_by_pwt.get((pcode, w, t), 0.0)
                if end_q > 1e-5 or prod_q > 1e-5 or shipped_q > 1e-5 or exp_q > 1e-5:
                    finished_goods_flows.append(
                        FinishedGoodsFlowItem(
                            period_index=t,
                            warehouse_code=w,
                            product_code=pcode,
                            produced_quantity=round(prod_q, 4),
                            shipped_quantity=round(shipped_q, 4),
                            ending_quantity=round(end_q, 4),
                            expired_quantity=round(exp_q, 4),
                        )
                    )
                if end_q > 1e-5 or exp_q > 1e-5:
                    inventory_trajectory.append(
                        InventoryTrajectoryItem(
                            period_index=t,
                            warehouse_code=w,
                            item_type="PRODUCT",
                            item_code=pcode,
                            ending_quantity=round(end_q, 4),
                            expired_quantity=round(exp_q, 4),
                        )
                    )
            for rcode in model.R:
                end_q = float(pyo.value(model.M[rcode, w, t]) or 0.0)
                received_q = float(pyo.value(model.rm_rec[rcode, w, t]) or 0.0)
                consumed_q = float(pyo.value(model.rm_cons[rcode, w, t]) or 0.0)
                exp_q = exp_rm_by_rwt.get((rcode, w, t), 0.0)
                if end_q > 1e-5 or received_q > 1e-5 or consumed_q > 1e-5 or exp_q > 1e-5:
                    material_flows.append(
                        MaterialFlowItem(
                            period_index=t,
                            warehouse_code=w,
                            raw_material_code=rcode,
                            received_quantity=round(received_q, 4),
                            consumed_quantity=round(consumed_q, 4),
                            ending_quantity=round(end_q, 4),
                            expired_quantity=round(exp_q, 4),
                        )
                    )
                if end_q > 1e-5 or exp_q > 1e-5:
                    inventory_trajectory.append(
                        InventoryTrajectoryItem(
                            period_index=t,
                            warehouse_code=w,
                            item_type="RAW_MATERIAL",
                            item_code=rcode,
                            ending_quantity=round(end_q, 4),
                            expired_quantity=round(exp_q, 4),
                        )
                    )

    # Serialize order allocations
    order_allocations: list[OrderAllocationItem] = []
    for ocode in model.O:
        o = order_map[ocode]
        wh_allocs: dict[str, float] = defaultdict(float)
        for w in model.W:
            for t in periods:
                val = float(pyo.value(model.alloc[ocode, w, t]) or 0.0)
                if val > 1e-5:
                    wh_allocs[w] += val
        alloc_total = sum(wh_allocs.values())
        unful = float(pyo.value(model.unfulfilled[ocode]) or 0.0)
        order_allocations.append(
            OrderAllocationItem(
                order_code=ocode,
                product_code=o.product_code,
                due_period_index=o.due_period_index,
                ordered_quantity=o.quantity,
                allocated_quantity=round(alloc_total, 4),
                unfulfilled_quantity=round(unful, 4),
                warehouse_allocations={k: round(v, 4) for k, v in wh_allocs.items()},
            )
        )

    # Serialize line utilization
    line_utilization: list[LineUtilizationItem] = []
    for t in periods:
        for lcode in model.L:
            line = line_map[lcode]
            ot_h = float(pyo.value(model.ot[lcode, t]) or 0.0)
            used_h = sum(
                (float(pyo.value(model.x[lcode, pcode, t]) or 0.0)) / caps[(lcode, pcode)].production_rate_per_hour
                for (lc, pcode) in model.LP
                if lc == lcode
            )
            avail = line.regular_hours_per_day + (
                line.max_overtime_hours_per_day if cfg.constraints.allow_overtime else 0.0
            )
            util_pct = (used_h / avail * 100.0) if avail > 0 else 0.0
            line_utilization.append(
                LineUtilizationItem(
                    period_index=t,
                    line_code=lcode,
                    regular_hours_available=line.regular_hours_per_day,
                    overtime_hours_used=round(ot_h, 4),
                    total_hours_used=round(used_h, 4),
                    utilization_pct=round(util_pct, 2),
                )
            )

    # Cost breakdown
    c_proc = sum(p.total_cost for p in procurement_plan)
    c_prod = sum(p.production_cost for p in production_plan)
    c_setup = sum(p.setup_cost for p in production_plan)
    c_ot = sum(
        line_map[l].overtime_cost_per_hour * float(pyo.value(model.ot[l, t]) or 0.0)
        for l in model.L
        for t in periods
    )
    c_hold = sum(
        prod_map[p].holding_cost_per_unit * float(pyo.value(model.I[p, w, t]) or 0.0)
        for p in model.P
        for w in model.W
        for t in periods
    ) + sum(
        mat_map[r].holding_cost_per_unit * float(pyo.value(model.M[r, w, t]) or 0.0)
        for r in model.R
        for w in model.W
        for t in periods
    )
    c_trans = sum(
        wh_map[w].transport_cost_per_unit * float(pyo.value(model.alloc[o, w, t]) or 0.0)
        for o in model.O
        for w in model.W
        for t in periods
    )
    c_waste = sum(
        prod_map[problem.inventory_batches[idx].item_code].waste_cost_per_unit
        * float(pyo.value(model.expire_fg_init[idx]) or 0.0)
        for idx in model.FG_EXP
    ) + sum(
        mat_map[problem.inventory_batches[idx].item_code].waste_cost_per_unit
        * float(pyo.value(model.expire_rm_init[idx]) or 0.0)
        for idx in model.RM_EXP
    )
    c_back = sum(
        order_map[a.order_code].backorder_penalty_per_unit * a.unfulfilled_quantity
        for a in order_allocations
    )
    c_total = c_proc + c_prod + c_setup + c_ot + c_hold + c_waste + c_trans + c_back
    has_supplier_risk_data = all(
        contract.reliability_score is not None and contract.on_time_rate is not None
        for contract in contracts.values()
    )
    supplier_risk_exposure = (
        sum(
            item.total_cost
            * (
                1.0
                - (
                    float(contracts[(item.supplier_code, item.raw_material_code)].reliability_score or 0.0)
                    + float(contracts[(item.supplier_code, item.raw_material_code)].on_time_rate or 0.0)
                )
                / 2.0
            )
            for item in procurement_plan
        )
        if has_supplier_risk_data
        else None
    )
    risk_exposure = (
        supplier_risk_exposure + c_back + c_waste + c_ot
        if supplier_risk_exposure is not None
        else None
    )

    breakdown = CostBreakdown(
        procurement_cost=round(c_proc, 2),
        production_cost=round(c_prod, 2),
        setup_cost=round(c_setup, 2),
        overtime_cost=round(c_ot, 2),
        holding_cost=round(c_hold, 2),
        waste_cost=round(c_waste, 2),
        transport_cost=round(c_trans, 2),
        backorder_penalty=round(c_back, 2),
        total_cost=round(c_total, 2),
    )

    total_dem = sum(o.quantity for o in problem.customer_orders)
    fulfilled = sum(a.allocated_quantity for a in order_allocations)
    unfulfilled_tot = sum(a.unfulfilled_quantity for a in order_allocations)
    expired_tot = sum(i.expired_quantity for i in inventory_trajectory)
    avg_util = (
        sum(lu.utilization_pct for lu in line_utilization) / len(line_utilization)
        if line_utilization
        else 0.0
    )

    kpis = OptimizationKPIs(
        total_demand_units=round(total_dem, 2),
        fulfilled_units=round(fulfilled, 2),
        unfulfilled_units=round(unfulfilled_tot, 2),
        service_level_pct=round((fulfilled / total_dem * 100.0) if total_dem > 0 else 100.0, 2),
        total_procurement_spend=round(c_proc, 2),
        budget_utilization_pct=round((c_proc / cfg.purchasing_budget * 100.0) if cfg.purchasing_budget > 0 else 0.0, 2),
        avg_line_utilization_pct=round(avg_util, 2),
        total_expired_units=round(expired_tot, 2),
        inventory_holding_cost=round(c_hold, 2),
        supplier_disruption_exposure=round(risk_exposure, 2) if risk_exposure is not None else None,
    )

    objective_unit_by_strategy = {
        ObjectiveStrategy.WEIGHTED: "weighted_cost_score",
        ObjectiveStrategy.COST: "currency",
        ObjectiveStrategy.FULFILLMENT: "unfulfilled_units",
        ObjectiveStrategy.INVENTORY: "currency_per_horizon",
        ObjectiveStrategy.RISK: "risk_exposure_currency",
    }
    objective_value = pyo.value(model.TotalObjective)
    if objective_value is None:
        message = "Solver returned a feasible status but no objective value."
        return OptimizationSolutionOutput(
            status=SolverStatus.UNKNOWN,
            solver_name="appsi_highs",
            solve_time_seconds=elapsed,
            objective_strategy=cfg.objective_strategy,
            objective_units=objective_unit_by_strategy[cfg.objective_strategy],
            infeasibility_reasons=[message],
            validation=ValidationReport(is_valid=False, violations=[message]),
        )
    solution = OptimizationSolutionOutput(
        status=status,
        solver_name="appsi_highs",
        solve_time_seconds=elapsed,
        objective_strategy=cfg.objective_strategy,
        objective_units=objective_unit_by_strategy[cfg.objective_strategy],
        mip_gap=cfg.mip_gap,
        objective_value=round(float(objective_value), 2),
        cost_breakdown=breakdown,
        production_plan=production_plan,
        procurement_plan=procurement_plan,
        order_shipments=order_shipments,
        finished_goods_flows=finished_goods_flows,
        material_flows=material_flows,
        inventory_trajectory=inventory_trajectory,
        order_allocations=order_allocations,
        line_utilization=line_utilization,
        kpis=kpis,
    )
    solution.validation = validate_solution(problem, solution)
    if not solution.validation.is_valid:
        solution.status = SolverStatus.UNKNOWN
        solution.infeasibility_reasons.extend(
            f"Independent validation failed: {violation}"
            for violation in solution.validation.violations
        )
    return solution
