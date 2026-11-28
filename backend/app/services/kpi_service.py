"""Descriptive KPI aggregation directly from PostgreSQL operational tables."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.master_data import BOMItem, ProductionLine, Product, RawMaterial, StorageZone
from app.models.operations import (
    CompanyBudget,
    CustomerOrder,
    DemandHistory,
    InventoryBatch,
    PlanningPeriod,
    PurchaseOrder,
)
from app.models.optimization import OptimizationRun
from app.schemas.optimization import OperationalAlert, OperationalKPIResponse
from app.services.data_quality import classify_data_sources
from app.services.demand_service import analyze_demand_from_db


def _in_date_range(value: date, start_date: date | None, end_date: date | None) -> bool:
    return (start_date is None or value >= start_date) and (end_date is None or value <= end_date)


def _rounded_unit_totals(totals: dict[str, float]) -> dict[str, float]:
    return {unit: round(totals[unit], 2) for unit in sorted(totals)}


def _single_unit_total(totals: dict[str, float]) -> float | None:
    if len(totals) > 1:
        return None
    return round(next(iter(totals.values())), 2) if totals else 0.0


def _get_plan_utilization(
    db: Session,
    horizon_days: int,
    start_date: date | None,
    end_date: date | None,
) -> tuple[float | None, str | None, OptimizationRun | None]:
    runs = db.scalars(
        select(OptimizationRun)
        .where(OptimizationRun.horizon_days == horizon_days)
        .order_by(OptimizationRun.created_at.desc())
    ).all()
    for run in runs:
        if run.status not in {"OPTIMAL", "FEASIBLE"}:
            continue
        if run.validation_report.get("is_valid") is not True:
            continue
        if not _in_date_range(run.created_at.date(), start_date, end_date):
            continue
        if not run.line_utilization:
            continue
        value = run.kpis.get("avg_line_utilization_pct")
        if isinstance(value, (int, float)):
            return round(float(value), 2), run.run_code, run
    return None, None, None


def compute_operational_kpis(
    db: Session,
    horizon_days: int = 7,
    start_date: date | None = None,
    end_date: date | None = None,
) -> OperationalKPIResponse:
    """Calculate live descriptive KPIs and explicit data-availability notes."""
    orders_query = select(CustomerOrder)
    if start_date is not None:
        orders_query = orders_query.where(CustomerOrder.order_date >= start_date)
    if end_date is not None:
        orders_query = orders_query.where(CustomerOrder.order_date <= end_date)
    orders = list(db.scalars(orders_query).all())
    open_orders = [order for order in orders if order.status == "OPEN"]

    product_rows = list(db.scalars(select(Product).order_by(Product.code)).all())
    products = {product.id: product for product in product_rows}
    materials = {material.id: material for material in db.scalars(select(RawMaterial)).all()}
    boms = list(db.scalars(select(BOMItem)).all())
    batches = list(db.scalars(select(InventoryBatch)).all())
    lines = list(
        db.scalars(select(ProductionLine).where(ProductionLine.is_active.is_(True))).all()
    )
    zones = list(db.scalars(select(StorageZone)).all())
    purchase_orders = list(db.scalars(select(PurchaseOrder)).all())
    periods = list(db.scalars(select(PlanningPeriod)).all())
    periods_by_index = {period.period_index: period for period in periods}
    budget = db.scalar(select(CompanyBudget))

    histories_query = select(DemandHistory).order_by(DemandHistory.history_date)
    if start_date is not None:
        histories_query = histories_query.where(DemandHistory.history_date >= start_date)
    if end_date is not None:
        histories_query = histories_query.where(DemandHistory.history_date <= end_date)
    histories = list(db.scalars(histories_query).all())

    available_finished_by_product: dict[int, float] = defaultdict(float)
    available_material_by_id: dict[int, float] = defaultdict(float)
    available_finished_by_unit: dict[str, float] = defaultdict(float)
    available_material_by_unit: dict[str, float] = defaultdict(float)
    total_ordered_by_unit: dict[str, float] = defaultdict(float)
    zone_used_volume: dict[int, float] = defaultdict(float)
    raw_material_inventory_value = 0.0
    expiring_soon = 0

    for batch in batches:
        if batch.status != "AVAILABLE" or batch.days_until_expiry < 0:
            continue
        if batch.days_until_expiry <= horizon_days:
            expiring_soon += 1
        if batch.item_type == "PRODUCT" and batch.product_id in products:
            product = products[batch.product_id]
            available_finished_by_product[product.id] += batch.quantity
            available_finished_by_unit[product.unit] += batch.quantity
            zone_used_volume[batch.storage_zone_id] += batch.quantity * product.volume_per_unit
        elif batch.item_type == "RAW_MATERIAL" and batch.raw_material_id in materials:
            material = materials[batch.raw_material_id]
            available_material_by_id[material.id] += batch.quantity
            available_material_by_unit[material.unit] += batch.quantity
            raw_material_inventory_value += batch.quantity * material.standard_cost
            zone_used_volume[batch.storage_zone_id] += batch.quantity * material.volume_per_unit

    open_order_units_by_product: dict[int, float] = defaultdict(float)
    for order in open_orders:
        open_order_units_by_product[order.product_id] += order.quantity
    for order in orders:
        product = products.get(order.product_id)
        if product is not None:
            total_ordered_by_unit[product.unit] += order.quantity

    # Allocate current finished goods by due period and priority; this deliberately
    # excludes future production and incoming inventory when identifying exposed orders.
    remaining_finished = dict(available_finished_by_product)
    orders_at_risk_count = 0
    potential_unfulfilled_by_unit: dict[str, float] = defaultdict(float)
    priority_rank = {"CRITICAL": 0, "HIGH": 1, "STANDARD": 2}
    for order in sorted(
        open_orders,
        key=lambda item: (
            item.due_period_index,
            priority_rank.get(item.priority, 3),
            item.order_code,
        ),
    ):
        current_stock = remaining_finished.get(order.product_id, 0.0)
        if order.quantity > current_stock + 1e-6:
            orders_at_risk_count += 1
        supplied = min(order.quantity, current_stock)
        remaining_finished[order.product_id] = current_stock - supplied
        unfulfilled = order.quantity - supplied
        product = products.get(order.product_id)
        if product is not None:
            potential_unfulfilled_by_unit[product.unit] += unfulfilled

    net_product_needed = {
        product_id: max(
            0.0,
            order_quantity - available_finished_by_product.get(product_id, 0.0),
        )
        for product_id, order_quantity in open_order_units_by_product.items()
    }
    required_material_by_id: dict[int, float] = defaultdict(float)
    for bom in boms:
        required_material_by_id[bom.raw_material_id] += (
            net_product_needed.get(bom.product_id, 0.0) * bom.quantity_per_unit
        )

    inbound_material_by_id: dict[int, float] = defaultdict(float)
    for purchase_order in purchase_orders:
        if purchase_order.status != "IN_TRANSIT":
            continue
        arrival_period = periods_by_index.get(purchase_order.expected_arrival_period_index)
        if arrival_period is None:
            continue
        if purchase_order.expected_arrival_period_index < 0 or purchase_order.expected_arrival_period_index >= horizon_days:
            continue
        if not _in_date_range(arrival_period.period_date, start_date, end_date):
            continue
        inbound_material_by_id[purchase_order.raw_material_id] += purchase_order.quantity

    shortage_codes = sorted(
        materials[material_id].code
        for material_id, required in required_material_by_id.items()
        if material_id in materials
        and required
        > available_material_by_id.get(material_id, 0.0)
        + inbound_material_by_id.get(material_id, 0.0)
        + 1e-6
    )

    ambient_capacity = sum(zone.capacity_volume for zone in zones if zone.storage_condition == "AMBIENT")
    cold_capacity = sum(zone.capacity_volume for zone in zones if zone.storage_condition == "COLD")
    ambient_used = sum(
        zone_used_volume.get(zone.id, 0.0)
        for zone in zones
        if zone.storage_condition == "AMBIENT"
    )
    cold_used = sum(
        zone_used_volume.get(zone.id, 0.0)
        for zone in zones
        if zone.storage_condition == "COLD"
    )

    historical_demand_by_product: dict[int, float] = defaultdict(float)
    historically_satisfied_by_product: dict[int, float] = defaultdict(float)
    historical_demand_by_unit: dict[str, float] = defaultdict(float)
    historically_fulfilled_by_unit: dict[str, float] = defaultdict(float)
    unfulfilled_demand_by_unit: dict[str, float] = defaultdict(float)
    for history in histories:
        product = products.get(history.product_id)
        if product is None:
            continue
        historical_demand_by_product[product.id] += history.quantity_demanded
        historically_satisfied_by_product[product.id] += min(
            history.quantity_demanded, history.quantity_fulfilled
        )
        historical_demand_by_unit[product.unit] += history.quantity_demanded
        historically_fulfilled_by_unit[product.unit] += history.quantity_fulfilled
        unfulfilled_demand_by_unit[product.unit] += max(
            0.0, history.quantity_demanded - history.quantity_fulfilled
        )
    product_fulfillment_rates = [
        historically_satisfied_by_product[product_id] / demanded * 100.0
        for product_id, demanded in historical_demand_by_product.items()
        if demanded > 0
    ]
    historical_fulfillment_pct = (
        sum(product_fulfillment_rates) / len(product_fulfillment_rates)
        if product_fulfillment_rates
        else None
    )

    period_by_order_index = {period.period_index: period for period in periods}
    undated_procurement_value = 0.0
    all_po_commitments = 0.0
    filtered_po_commitments = 0.0
    filtered_in_transit_commitments = 0.0
    has_undated_purchase_order = False
    has_undated_in_transit_order = False
    for purchase_order in purchase_orders:
        if purchase_order.status in {"CANCELLED", "CANCELED", "REJECTED"}:
            continue
        value = purchase_order.quantity * purchase_order.unit_price
        all_po_commitments += value
        order_period = period_by_order_index.get(purchase_order.order_period_index)
        if order_period is None:
            has_undated_purchase_order = True
            undated_procurement_value += value
            if purchase_order.status == "IN_TRANSIT":
                has_undated_in_transit_order = True
        elif _in_date_range(order_period.period_date, start_date, end_date):
            filtered_po_commitments += value
            if purchase_order.status == "IN_TRANSIT":
                filtered_in_transit_commitments += value

    date_filter_applied = start_date is not None or end_date is not None
    purchase_order_commitments = (
        None
        if date_filter_applied and has_undated_purchase_order
        else filtered_po_commitments if date_filter_applied else all_po_commitments
    )
    in_transit_po_value = sum(
        purchase_order.quantity * purchase_order.unit_price
        for purchase_order in purchase_orders
        if purchase_order.status == "IN_TRANSIT"
    )
    in_transit_po_commitment = (
        None
        if date_filter_applied and has_undated_in_transit_order
        else filtered_in_transit_commitments if date_filter_applied else in_transit_po_value
    )

    demand_response = analyze_demand_from_db(
        db,
        horizon_days=horizon_days,
        start_date=start_date,
        end_date=end_date,
        products=product_rows,
        histories=histories,
        orders=orders,
        batches=batches,
    )
    forecast_has_gaps = not demand_response.products or any(
        product.insufficient_history
        or product.forecast_7d_total is None
        or product.forecast_horizon_total is None
        for product in demand_response.products
    )
    forecast_7d_by_unit: dict[str, float] = defaultdict(float)
    forecast_horizon_by_unit: dict[str, float] = defaultdict(float)
    if not forecast_has_gaps:
        products_by_code = {product.code: product for product in products.values()}
        for product_forecast in demand_response.products:
            product = products_by_code.get(product_forecast.product_code)
            if (
                product is None
                or product_forecast.forecast_7d_total is None
                or product_forecast.forecast_horizon_total is None
            ):
                continue
            forecast_7d_by_unit[product.unit] += product_forecast.forecast_7d_total
            forecast_horizon_by_unit[product.unit] += product_forecast.forecast_horizon_total
    forecast_7d = (
        _single_unit_total(forecast_7d_by_unit) if not forecast_has_gaps else None
    )
    forecast_horizon = (
        _single_unit_total(forecast_horizon_by_unit) if not forecast_has_gaps else None
    )
    coverage_values = [
        product_forecast.stock_coverage_days
        for product_forecast in demand_response.products
        if product_forecast.stock_coverage_days is not None
    ]
    stock_coverage_days = (
        min(coverage_values)
        if not forecast_has_gaps
        and coverage_values
        and len(coverage_values) == len(demand_response.products)
        else None
    )

    capacity_hours_7d = sum(line.regular_hours_per_day * 7 for line in lines)
    capacity_hours_horizon = sum(line.regular_hours_per_day * horizon_days for line in lines)
    utilization, utilization_run_code, utilization_run = _get_plan_utilization(
        db, horizon_days, start_date, end_date
    )

    data_records = [
        *orders,
        *histories,
        *batches,
        *products.values(),
        *materials.values(),
        *boms,
        *lines,
        *zones,
        *purchase_orders,
        *periods,
    ]
    if budget is not None:
        data_records.append(budget)
    if utilization_run is not None:
        data_records.append(utilization_run)
    data_classification = classify_data_sources(
        record.is_simulated for record in data_records
    )

    alerts: list[OperationalAlert] = []
    if shortage_codes:
        alerts.append(
            OperationalAlert(
                severity="CRITICAL",
                domain="Procurement",
                title=f"{len(shortage_codes)} Raw Materials Short for {horizon_days}-Day Demand",
                detail=f"Materials requiring new purchase orders: {', '.join(shortage_codes[:6])}",
            )
        )
    if expiring_soon > 0:
        alerts.append(
            OperationalAlert(
                severity="WARNING",
                domain="Inventory",
                title=f"{expiring_soon} Inventory Batches Expiring Within {horizon_days} Days",
                detail="Prioritize FEFO allocation or consumption to avoid expiration waste.",
            )
        )
    high_risk_products = [
        product.product_code
        for product in demand_response.products
        if product.stockout_risk == "HIGH"
    ]
    if high_risk_products:
        alerts.append(
            OperationalAlert(
                severity="WARNING",
                domain="Demand",
                title=f"{len(high_risk_products)} Products at High Stockout Risk",
                detail=f"Products with open orders exceeding current stock: {', '.join(high_risk_products[:6])}",
            )
        )

    metric_notes = {
        "orders_at_risk_count": (
            "Open orders not fully coverable by current unexpired finished-goods stock, "
            "allocated by due period and priority; planned production and incoming stock are excluded."
        ),
        "order_fulfillment_rate_pct": (
            "Unavailable: customer orders have no delivered or fulfilled quantity field. "
            "Historical demand fulfillment is reported separately."
        ),
        "quantity_totals": (
            "Quantity aggregates are reported by product unit. A scalar is returned only "
            "when the selected records share one unit; otherwise use the corresponding by_unit field."
        ),
        "historical_demand_fulfillment_rate_pct": (
            "Unweighted arithmetic mean of per-product fulfilled-demand percentages, "
            "capped at 100% per product; quantities across different units are not summed."
        ),
        "stock_coverage_days": (
            "Minimum product-level on-hand stock coverage, using each product's blended "
            "daily historical demand. Unavailable if any product lacks three observations."
        ),
        "inventory_value": (
            "Unavailable: finished goods have no unit manufacturing or book cost. "
            "Raw-material inventory value is provided separately at standard cost."
        ),
        "materials_below_reorder_threshold_count": (
            "Unavailable: raw materials do not define a reorder threshold."
        ),
        "production_capacity_utilization_pct": (
            "Solver-reported mean planned line utilization across line-period entries; "
            "this is not actual production utilization."
        ),
        "production_plan_completion_pct": (
            "Unavailable: actual production completion records are not modeled."
        ),
        "procurement_expenditure": (
            "Unavailable: the database records purchase-order quantities and prices, "
            "but not paid or invoiced expenditure."
        ),
        "in_transit_po_spend": (
            "Legacy field: this value represents in-transit purchase-order commitments, "
            "not paid expenditure."
        ),
        "purchase_order_commitments": (
            "Sum of non-cancelled purchase-order quantity × unit price. "
            "The PO model has no currency field; values are assumed to use the budget currency."
        ),
        "forecasted_demand": (
            "Statistical baseline from date-filtered demand history, grouped by product unit. "
            "A scalar is unavailable across unlike units or when any product has fewer than "
            "three observations in the selected date range."
        ),
        "inventory_snapshot": (
            "Inventory balances and valuation use the current snapshot; selecting dates "
            "does not reconstruct historical stock."
        ),
    }
    if date_filter_applied and has_undated_purchase_order:
        metric_notes["purchase_order_commitments"] += (
            " Date-filtered total is unavailable because one or more purchase orders have "
            "an unmapped order_period_index."
        )

    return OperationalKPIResponse(
        is_simulated=data_classification == "simulated",
        data_classification=data_classification,
        start_date=start_date,
        end_date=end_date,
        horizon_days=horizon_days,
        total_customer_orders=len(orders),
        total_ordered_units=_single_unit_total(total_ordered_by_unit),
        total_ordered_by_unit=_rounded_unit_totals(total_ordered_by_unit),
        open_orders_count=len(open_orders),
        orders_at_risk_count=orders_at_risk_count,
        order_fulfillment_rate_pct=None,
        historical_demand_units=_single_unit_total(historical_demand_by_unit),
        historical_demand_units_by_unit=_rounded_unit_totals(historical_demand_by_unit),
        historically_fulfilled_units=_single_unit_total(historically_fulfilled_by_unit),
        historically_fulfilled_units_by_unit=_rounded_unit_totals(historically_fulfilled_by_unit),
        historical_demand_fulfillment_rate_pct=(
            round(historical_fulfillment_pct, 2)
            if historical_fulfillment_pct is not None
            else None
        ),
        unfulfilled_demand_units=_single_unit_total(unfulfilled_demand_by_unit),
        unfulfilled_demand_units_by_unit=_rounded_unit_totals(unfulfilled_demand_by_unit),
        stock_coverage_days=(
            round(stock_coverage_days, 2) if stock_coverage_days is not None else None
        ),
        forecasted_demand_7d=forecast_7d,
        forecasted_demand_horizon=forecast_horizon,
        forecasted_demand_7d_by_unit=_rounded_unit_totals(forecast_7d_by_unit),
        forecasted_demand_horizon_by_unit=_rounded_unit_totals(forecast_horizon_by_unit),
        available_finished_units=_single_unit_total(available_finished_by_unit),
        available_finished_units_by_unit=_rounded_unit_totals(available_finished_by_unit),
        available_raw_material_units=_single_unit_total(available_material_by_unit),
        available_raw_material_units_by_unit=_rounded_unit_totals(available_material_by_unit),
        inventory_batch_count=len(batches),
        inventory_value=None,
        raw_material_inventory_value=round(raw_material_inventory_value, 2),
        raw_material_shortage_count=len(shortage_codes),
        raw_material_shortage_codes=shortage_codes,
        materials_below_reorder_threshold_count=None,
        expiring_soon_batches=expiring_soon,
        production_capacity_hours_7d=round(capacity_hours_7d, 2),
        production_capacity_hours_horizon=round(capacity_hours_horizon, 2),
        production_capacity_utilization_pct=utilization,
        production_capacity_utilization_run_code=utilization_run_code,
        production_plan_completion_pct=None,
        purchasing_budget=(
            round(budget.total_purchasing_budget, 2) if budget is not None else None
        ),
        purchase_order_commitments=(
            round(purchase_order_commitments, 2)
            if purchase_order_commitments is not None
            else None
        ),
        procurement_expenditure=None,
        in_transit_po_spend=(
            round(in_transit_po_commitment, 2)
            if in_transit_po_commitment is not None
            else None
        ),
        undated_procurement_value=round(undated_procurement_value, 2),
        procurement_expenditure_is_complete=False,
        currency=budget.currency if budget is not None else None,
        ambient_utilization_pct=(
            round(ambient_used / ambient_capacity * 100.0, 2)
            if ambient_capacity > 0
            else None
        ),
        cold_utilization_pct=(
            round(cold_used / cold_capacity * 100.0, 2) if cold_capacity > 0 else None
        ),
        potential_unfulfilled_units_without_plan=_single_unit_total(potential_unfulfilled_by_unit),
        potential_unfulfilled_units_by_unit=_rounded_unit_totals(potential_unfulfilled_by_unit),
        metric_notes=metric_notes,
        operational_alerts=alerts,
    )
