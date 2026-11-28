"""Pyomo MILP formulation for multi-period pharmaceutical procurement, production, inventory, and fulfillment."""

from __future__ import annotations

from collections import defaultdict

import pyomo.environ as pyo

from app.or_engine.schemas import ObjectiveStrategy, OptimizationProblemInput


def build_milp_model(problem: OptimizationProblemInput) -> pyo.ConcreteModel:
    """Construct the coordinated multi-period MILP model from validated problem inputs."""
    cfg = problem.config
    H = cfg.horizon_days
    periods = list(range(H))

    prod_map = {p.code: p for p in problem.products}
    mat_map = {m.code: m for m in problem.raw_materials}
    line_map = {l.code: l for l in problem.production_lines if l.is_active}
    wh_map = {w.code: w for w in problem.warehouses}
    order_map = {o.order_code: o for o in problem.customer_orders}

    P = list(prod_map.keys())
    R = list(mat_map.keys())
    L = list(line_map.keys())
    W = list(wh_map.keys())
    O = list(order_map.keys())

    # Active supplier contracts keyed by (supplier_code, raw_material_code)
    contracts = {
        (c.supplier_code, c.raw_material_code): c
        for c in problem.supplier_contracts
        if c.is_active and c.raw_material_code in mat_map
    }
    SM = list(contracts.keys())

    # Line-product capabilities
    caps = {
        (c.line_code, c.product_code): c
        for c in problem.line_capabilities
        if c.line_code in line_map and c.product_code in prod_map
    }
    LP = list(caps.keys())

    # BOM map: (product_code, raw_material_code) -> qty_per_unit
    bom = {(b.product_code, b.raw_material_code): b.quantity_per_unit for b in problem.bom_items}

    # Warehouse zone capacities by (warehouse_code, storage_condition)
    zone_cap: dict[tuple[str, str], float] = defaultdict(float)
    for z in problem.storage_zones:
        zone_cap[(z.warehouse_code, z.storage_condition)] += z.capacity_volume

    def wh_accepts(wcode: str, cond: str) -> bool:
        if not cfg.constraints.enforce_storage_conditions:
            return True
        return zone_cap.get((wcode, cond), 0.0) > 1e-9

    # Initial inventory & finite-horizon expiring batches
    init_fg: dict[tuple[str, str], float] = defaultdict(float)
    init_rm: dict[tuple[str, str], float] = defaultdict(float)
    expiring_fg_batches: list[tuple[int, str, str, float, int]] = []  # (idx, p, w, qty, exp_t)
    expiring_rm_batches: list[tuple[int, str, str, float, int]] = []  # (idx, r, w, qty, exp_t)

    for idx, b in enumerate(problem.inventory_batches):
        if b.status != "AVAILABLE" or b.quantity <= 0 or b.warehouse_code not in wh_map:
            continue
        if cfg.constraints.enforce_expiration and b.days_until_expiry < 0:
            continue
        if b.item_type == "PRODUCT" and b.item_code in prod_map:
            init_fg[(b.item_code, b.warehouse_code)] += b.quantity
            if cfg.constraints.enforce_expiration and 0 <= b.days_until_expiry < H:
                expiring_fg_batches.append((idx, b.item_code, b.warehouse_code, b.quantity, b.days_until_expiry))
        elif b.item_type == "RAW_MATERIAL" and b.item_code in mat_map:
            init_rm[(b.item_code, b.warehouse_code)] += b.quantity
            if cfg.constraints.enforce_expiration and 0 <= b.days_until_expiry < H:
                expiring_rm_batches.append((idx, b.item_code, b.warehouse_code, b.quantity, b.days_until_expiry))

    # In-transit POs arriving within horizon
    in_transit_rm: dict[tuple[str, int], float] = defaultdict(float)
    for po in problem.in_transit_pos:
        if po.raw_material_code in mat_map and 0 <= po.arrival_period_index < H:
            in_transit_rm[(po.raw_material_code, po.arrival_period_index)] += po.quantity

    m = pyo.ConcreteModel(name="KPH_OptiMind_MILP")
    m.T = pyo.Set(initialize=periods)
    m.P = pyo.Set(initialize=P)
    m.R = pyo.Set(initialize=R)
    m.L = pyo.Set(initialize=L)
    m.W = pyo.Set(initialize=W)
    m.O = pyo.Set(initialize=O)
    m.SM = pyo.Set(initialize=SM, dimen=2)
    m.LP = pyo.Set(initialize=LP, dimen=2)

    # Big-M for production per (line, product, t)
    def max_prod_bound(lcode: str, pcode: str) -> float:
        line = line_map[lcode]
        cap = caps[(lcode, pcode)]
        max_h = line.regular_hours_per_day + (
            line.max_overtime_hours_per_day if cfg.constraints.allow_overtime else 0.0
        )
        return max(0.0, max_h * cap.production_rate_per_hour)

    # Decision variables
    m.x = pyo.Var(m.LP, m.T, domain=pyo.NonNegativeReals)  # Production qty
    m.y = pyo.Var(m.LP, m.T, domain=pyo.Binary)            # Line setup binary
    m.ot = pyo.Var(m.L, m.T, domain=pyo.NonNegativeReals)  # Overtime hours

    m.q = pyo.Var(m.SM, m.T, domain=pyo.NonNegativeReals)  # Procurement qty
    m.z = pyo.Var(m.SM, m.T, domain=pyo.Binary)            # Order placement binary

    m.I = pyo.Var(m.P, m.W, m.T, domain=pyo.NonNegativeReals)  # Finished goods inventory
    m.M = pyo.Var(m.R, m.W, m.T, domain=pyo.NonNegativeReals)  # Raw material inventory

    m.fg_prod = pyo.Var(m.P, m.W, m.T, domain=pyo.NonNegativeReals)  # Production placed into WH
    m.rm_rec = pyo.Var(m.R, m.W, m.T, domain=pyo.NonNegativeReals)   # RM received into WH
    m.rm_cons = pyo.Var(m.R, m.W, m.T, domain=pyo.NonNegativeReals)  # RM consumed from WH

    m.alloc = pyo.Var(m.O, m.W, m.T, domain=pyo.NonNegativeReals)    # Order shipments
    m.unfulfilled = pyo.Var(m.O, domain=pyo.NonNegativeReals)        # Unfulfilled order qty

    # Expiring lot variables
    fg_exp_indices = [b[0] for b in expiring_fg_batches]
    rm_exp_indices = [b[0] for b in expiring_rm_batches]
    fg_exp_map = {b[0]: b for b in expiring_fg_batches}
    rm_exp_map = {b[0]: b for b in expiring_rm_batches}

    fg_use_pairs = [(idx, t) for idx, _p, _w, _q, exp_t in expiring_fg_batches for t in range(exp_t + 1)]
    rm_use_pairs = [(idx, t) for idx, _r, _w, _q, exp_t in expiring_rm_batches for t in range(exp_t + 1)]

    m.FG_EXP = pyo.Set(initialize=fg_exp_indices)
    m.RM_EXP = pyo.Set(initialize=rm_exp_indices)
    m.FG_USE = pyo.Set(initialize=fg_use_pairs, dimen=2)
    m.RM_USE = pyo.Set(initialize=rm_use_pairs, dimen=2)

    m.use_fg_init = pyo.Var(m.FG_USE, domain=pyo.NonNegativeReals)
    m.expire_fg_init = pyo.Var(m.FG_EXP, domain=pyo.NonNegativeReals)
    m.use_rm_init = pyo.Var(m.RM_USE, domain=pyo.NonNegativeReals)
    m.expire_rm_init = pyo.Var(m.RM_EXP, domain=pyo.NonNegativeReals)

    # 1. Line setup linking & overtime bounds
    def setup_link_rule(mod, lcode, pcode, t):
        return mod.x[lcode, pcode, t] <= max_prod_bound(lcode, pcode) * mod.y[lcode, pcode, t]

    m.SetupLink = pyo.Constraint(m.LP, m.T, rule=setup_link_rule)

    def line_capacity_rule(mod, lcode, t):
        line = line_map[lcode]
        used_hrs = sum(
            mod.x[lcode, pcode, t] / caps[(lcode, pcode)].production_rate_per_hour
            for (lc, pcode) in LP
            if lc == lcode
        )
        return used_hrs <= line.regular_hours_per_day + mod.ot[lcode, t]

    m.LineCapacity = pyo.Constraint(m.L, m.T, rule=line_capacity_rule)

    def overtime_bound_rule(mod, lcode, t):
        max_ot = line_map[lcode].max_overtime_hours_per_day if cfg.constraints.allow_overtime else 0.0
        return mod.ot[lcode, t] <= max_ot

    m.OvertimeBound = pyo.Constraint(m.L, m.T, rule=overtime_bound_rule)

    # 2. Supplier MOQ & daily capacity
    def sup_moq_rule(mod, scode, rcode, t):
        c = contracts[(scode, rcode)]
        return mod.q[scode, rcode, t] >= c.moq * mod.z[scode, rcode, t]

    m.SupplierMOQ = pyo.Constraint(m.SM, m.T, rule=sup_moq_rule)

    def sup_cap_rule(mod, scode, rcode, t):
        c = contracts[(scode, rcode)]
        return mod.q[scode, rcode, t] <= c.max_daily_capacity * mod.z[scode, rcode, t]

    m.SupplierCap = pyo.Constraint(m.SM, m.T, rule=sup_cap_rule)

    # 3. Purchasing budget
    def budget_rule(mod):
        return (
            sum(
                contracts[(scode, rcode)].unit_price * mod.q[scode, rcode, t]
                for (scode, rcode) in SM
                for t in periods
            )
            <= cfg.purchasing_budget
        )

    m.PurchasingBudget = pyo.Constraint(rule=budget_rule)

    # 4. Raw material receipts (lead times + in-transit POs) and BOM consumption coupling
    def rm_receipt_link_rule(mod, rcode, t):
        ordered_arriving = sum(
            mod.q[scode, rcode, t - contracts[(scode, rcode)].lead_time_days]
            for (scode, rc) in SM
            if rc == rcode and 0 <= t - contracts[(scode, rcode)].lead_time_days < H
        )
        return sum(mod.rm_rec[rcode, w, t] for w in W) == ordered_arriving + in_transit_rm.get((rcode, t), 0.0)

    m.RMReceiptLink = pyo.Constraint(m.R, m.T, rule=rm_receipt_link_rule)

    def rm_consumption_link_rule(mod, rcode, t):
        bom_need = sum(
            bom[(pcode, rcode)] * mod.x[lcode, pcode, t]
            for (lcode, pcode) in LP
            if (pcode, rcode) in bom
        )
        return sum(mod.rm_cons[rcode, w, t] for w in W) == bom_need

    m.RMConsumptionLink = pyo.Constraint(m.R, m.T, rule=rm_consumption_link_rule)

    # 5. Production placement into compatible warehouses
    def fg_prod_link_rule(mod, pcode, t):
        total_prod = sum(mod.x[lcode, pcode, t] for (lcode, pc) in LP if pc == pcode)
        return sum(mod.fg_prod[pcode, w, t] for w in W) == total_prod

    m.FGProdLink = pyo.Constraint(m.P, m.T, rule=fg_prod_link_rule)

    # 6. Storage condition compatibility (fix incompatible warehouse flows/inventories to 0)
    if cfg.constraints.enforce_storage_conditions:
        for pcode in P:
            cond = prod_map[pcode].storage_condition
            for w in W:
                if not wh_accepts(w, cond):
                    for t in periods:
                        m.fg_prod[pcode, w, t].fix(0.0)
                        if init_fg.get((pcode, w), 0.0) == 0.0:
                            m.I[pcode, w, t].fix(0.0)
                        for ocode in O:
                            if order_map[ocode].product_code == pcode:
                                m.alloc[ocode, w, t].fix(0.0)
        for rcode in R:
            cond = mat_map[rcode].storage_condition
            for w in W:
                if not wh_accepts(w, cond):
                    for t in periods:
                        m.rm_rec[rcode, w, t].fix(0.0)
                        if init_rm.get((rcode, w), 0.0) == 0.0:
                            m.M[rcode, w, t].fix(0.0)

    # 7. Inventory balances (with expiring initial batches)
    def rm_balance_rule(mod, rcode, w, t):
        exp_here = sum(
            mod.expire_rm_init[idx]
            for idx, rc, wc, _q, exp_t in expiring_rm_batches
            if rc == rcode and wc == w and exp_t == t
        )
        prev = init_rm.get((rcode, w), 0.0) if t == 0 else mod.M[rcode, w, t - 1]
        return mod.M[rcode, w, t] == prev + mod.rm_rec[rcode, w, t] - mod.rm_cons[rcode, w, t] - exp_here

    m.RMBalance = pyo.Constraint(m.R, m.W, m.T, rule=rm_balance_rule)

    def fg_balance_rule(mod, pcode, w, t):
        exp_here = sum(
            mod.expire_fg_init[idx]
            for idx, pc, wc, _q, exp_t in expiring_fg_batches
            if pc == pcode and wc == w and exp_t == t
        )
        shipped = sum(
            mod.alloc[ocode, w, t]
            for ocode in O
            if order_map[ocode].product_code == pcode
        )
        prev = init_fg.get((pcode, w), 0.0) if t == 0 else mod.I[pcode, w, t - 1]
        return mod.I[pcode, w, t] == prev + mod.fg_prod[pcode, w, t] - shipped - exp_here

    m.FGBalance = pyo.Constraint(m.P, m.W, m.T, rule=fg_balance_rule)

    # Expiring lot conservation & usage linking
    if expiring_rm_batches:
        def rm_exp_conserve_rule(mod, idx):
            _i, _r, _w, qty, exp_t = rm_exp_map[idx]
            return sum(mod.use_rm_init[idx, t] for t in range(exp_t + 1)) + mod.expire_rm_init[idx] == qty

        m.RMExpConserve = pyo.Constraint(m.RM_EXP, rule=rm_exp_conserve_rule)

        def rm_exp_use_link_rule(mod, rcode, w, t):
            matching = [idx for idx, rc, wc, _q, exp_t in expiring_rm_batches if rc == rcode and wc == w and t <= exp_t]
            if not matching:
                return pyo.Constraint.Skip
            return sum(mod.use_rm_init[idx, t] for idx in matching) <= mod.rm_cons[rcode, w, t]

        m.RMExpUseLink = pyo.Constraint(m.R, m.W, m.T, rule=rm_exp_use_link_rule)

    if expiring_fg_batches:
        def fg_exp_conserve_rule(mod, idx):
            _i, _p, _w, qty, exp_t = fg_exp_map[idx]
            return sum(mod.use_fg_init[idx, t] for t in range(exp_t + 1)) + mod.expire_fg_init[idx] == qty

        m.FGExpConserve = pyo.Constraint(m.FG_EXP, rule=fg_exp_conserve_rule)

        def fg_exp_use_link_rule(mod, pcode, w, t):
            matching = [idx for idx, pc, wc, _q, exp_t in expiring_fg_batches if pc == pcode and wc == w and t <= exp_t]
            if not matching:
                return pyo.Constraint.Skip
            shipped = sum(mod.alloc[ocode, w, t] for ocode in O if order_map[ocode].product_code == pcode)
            return sum(mod.use_fg_init[idx, t] for idx in matching) <= shipped

        m.FGExpUseLink = pyo.Constraint(m.P, m.W, m.T, rule=fg_exp_use_link_rule)

    # 8. Warehouse zone capacity constraints (Ambient & Cold)
    if cfg.constraints.enforce_warehouse_capacity:
        wh_cond_pairs = [(w, cond) for w in W for cond in ("AMBIENT", "COLD") if zone_cap.get((w, cond), 0.0) > 0]
        m.WC = pyo.Set(initialize=wh_cond_pairs, dimen=2)

        def wh_capacity_rule(mod, w, cond, t):
            fg_vol = sum(
                prod_map[pcode].volume_per_unit * mod.I[pcode, w, t]
                for pcode in P
                if prod_map[pcode].storage_condition == cond
            )
            rm_vol = sum(
                mat_map[rcode].volume_per_unit * mod.M[rcode, w, t]
                for rcode in R
                if mat_map[rcode].storage_condition == cond
            )
            return fg_vol + rm_vol <= zone_cap[(w, cond)]

        m.WarehouseCapacity = pyo.Constraint(m.WC, m.T, rule=wh_capacity_rule)

    # 9. Customer order fulfillment & delivery deadlines
    for ocode in O:
        o = order_map[ocode]
        if cfg.constraints.enforce_order_deadlines:
            for w in W:
                for t in periods:
                    if t > o.due_period_index:
                        m.alloc[ocode, w, t].fix(0.0)
        if not o.allow_partial:
            m.unfulfilled[ocode].fix(0.0)

    def order_fulfillment_rule(mod, ocode):
        o = order_map[ocode]
        max_t = min(o.due_period_index, H - 1) if cfg.constraints.enforce_order_deadlines else (H - 1)
        shipped = sum(mod.alloc[ocode, w, t] for w in W for t in range(max_t + 1))
        return shipped + mod.unfulfilled[ocode] == o.quantity

    m.OrderFulfillment = pyo.Constraint(m.O, rule=order_fulfillment_rule)

    if cfg.minimum_service_level_pct is not None:
        min_fulfilled = sum(o.quantity for o in problem.customer_orders) * (
            cfg.minimum_service_level_pct / 100.0
        )
        m.MinimumServiceLevel = pyo.Constraint(
            expr=sum(m.unfulfilled[o] for o in O)
            <= sum(o.quantity for o in problem.customer_orders) - min_fulfilled
        )

    if cfg.minimum_ending_inventory_by_product:
        m.MinimumProductInventory = pyo.Constraint(
            cfg.minimum_ending_inventory_by_product.keys(),
            rule=lambda mod, pcode: sum(mod.I[pcode, w, H - 1] for w in W)
            >= cfg.minimum_ending_inventory_by_product[pcode],
        )

    if cfg.minimum_ending_inventory_by_material:
        m.MinimumMaterialInventory = pyo.Constraint(
            cfg.minimum_ending_inventory_by_material.keys(),
            rule=lambda mod, rcode: sum(mod.M[rcode, w, H - 1] for w in W)
            >= cfg.minimum_ending_inventory_by_material[rcode],
        )

    # 10. Objective function
    w_cost = cfg.objective_weights.cost_weight
    w_serv = cfg.objective_weights.service_weight
    w_waste = cfg.objective_weights.waste_weight

    proc_expr = sum(
        contracts[(s, r)].unit_price * m.q[s, r, t] for (s, r) in SM for t in periods
    )
    prod_expr = sum(
        caps[(l, p)].production_cost_per_unit * m.x[l, p, t] for (l, p) in LP for t in periods
    )
    setup_expr = sum(
        caps[(l, p)].setup_cost * m.y[l, p, t] for (l, p) in LP for t in periods
    )
    ot_expr = sum(
        line_map[l].overtime_cost_per_hour * m.ot[l, t] for l in L for t in periods
    )
    hold_expr = sum(
        prod_map[p].holding_cost_per_unit * m.I[p, w, t] for p in P for w in W for t in periods
    ) + sum(
        mat_map[r].holding_cost_per_unit * m.M[r, w, t] for r in R for w in W for t in periods
    )
    trans_expr = sum(
        wh_map[w].transport_cost_per_unit * m.alloc[o, w, t] for o in O for w in W for t in periods
    )
    waste_expr = sum(
        prod_map[fg_exp_map[idx][1]].waste_cost_per_unit * m.expire_fg_init[idx] for idx in fg_exp_indices
    ) + sum(
        mat_map[rm_exp_map[idx][1]].waste_cost_per_unit * m.expire_rm_init[idx] for idx in rm_exp_indices
    )
    backorder_expr = sum(
        order_map[o].backorder_penalty_per_unit * m.unfulfilled[o] for o in O
    )

    weighted_cost_expr = (
        w_cost * (proc_expr + prod_expr + setup_expr + ot_expr + hold_expr + trans_expr)
        + w_waste * waste_expr
        + w_serv * backorder_expr
    )
    full_cost_expr = proc_expr + prod_expr + setup_expr + ot_expr + hold_expr + trans_expr + waste_expr + backorder_expr
    risk_supplier_expr = sum(
        contracts[(scode, rcode)].unit_price
        * (
            1.0
            - (
                float(contracts[(scode, rcode)].reliability_score or 0.0)
                + float(contracts[(scode, rcode)].on_time_rate or 0.0)
            )
            / 2.0
        )
        * m.q[scode, rcode, t]
        for (scode, rcode) in SM
        for t in periods
    )
    risk_expr = risk_supplier_expr + backorder_expr + waste_expr + ot_expr

    strategy = cfg.objective_strategy
    if strategy == ObjectiveStrategy.WEIGHTED:
        objective_expr = weighted_cost_expr
    elif strategy == ObjectiveStrategy.COST:
        objective_expr = full_cost_expr
    elif strategy == ObjectiveStrategy.FULFILLMENT:
        objective_expr = sum(m.unfulfilled[o] for o in O)
    elif strategy == ObjectiveStrategy.INVENTORY:
        objective_expr = hold_expr
    else:
        objective_expr = risk_expr

    m.TotalObjective = pyo.Objective(expr=objective_expr, sense=pyo.minimize)
    return m
