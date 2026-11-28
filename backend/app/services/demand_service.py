"""Statistical demand analysis, baseline forecasting, anomaly detection, and stockout risk."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.master_data import Product
from app.models.operations import CustomerOrder, DemandHistory, InventoryBatch
from app.schemas.optimization import DemandAnalysisResponse, ProductDemandForecast
from app.services.data_quality import classify_data_sources


def analyze_demand_from_db(
    db: Session,
    horizon_days: int = 7,
    product_code_filter: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    products: list[Product] | None = None,
    histories: list[DemandHistory] | None = None,
    orders: list[CustomerOrder] | None = None,
    batches: list[InventoryBatch] | None = None,
) -> DemandAnalysisResponse:
    """Compute statistical baseline forecasts, z-score anomalies, and stockout risks from DemandHistory."""
    if products is None:
        products = list(db.scalars(select(Product).order_by(Product.code)).all())
    if product_code_filter:
        code_norm = product_code_filter.strip().upper()
        products = [p for p in products if p.code == code_norm]

    if histories is None:
        history_query = select(DemandHistory).order_by(DemandHistory.history_date)
        if start_date is not None:
            history_query = history_query.where(DemandHistory.history_date >= start_date)
        if end_date is not None:
            history_query = history_query.where(DemandHistory.history_date <= end_date)
        histories = list(db.scalars(history_query).all())
    if orders is None:
        orders_query = select(CustomerOrder).where(CustomerOrder.status == "OPEN")
        if start_date is not None:
            orders_query = orders_query.where(CustomerOrder.order_date >= start_date)
        if end_date is not None:
            orders_query = orders_query.where(CustomerOrder.order_date <= end_date)
        orders = list(db.scalars(orders_query).all())
    else:
        orders = [
            order for order in orders
            if order.status == "OPEN"
            and (start_date is None or order.order_date >= start_date)
            and (end_date is None or order.order_date <= end_date)
        ]
    if batches is None:
        batches = list(db.scalars(select(InventoryBatch)).all())
    data_classification = classify_data_sources(
        record.is_simulated for record in [*histories, *orders, *batches]
    )

    hist_by_prod: dict[int, list[DemandHistory]] = defaultdict(list)
    for h in histories:
        hist_by_prod[h.product_id].append(h)

    open_orders_by_prod: dict[int, float] = defaultdict(float)
    for o in orders:
        open_orders_by_prod[o.product_id] += o.quantity

    fg_stock_by_prod: dict[int, float] = defaultdict(float)
    for b in batches:
        if b.item_type == "PRODUCT" and b.product_id and b.status == "AVAILABLE" and b.days_until_expiry >= 0:
            fg_stock_by_prod[b.product_id] += b.quantity

    forecasts: list[ProductDemandForecast] = []
    history_series_by_date: dict[str, dict] = defaultdict(dict)

    for p in products:
        rows = hist_by_prod.get(p.id, [])
        vals = [r.quantity_demanded for r in rows]
        for r in rows:
            d_str = r.history_date.isoformat()
            history_series_by_date[d_str]["date"] = d_str
            history_series_by_date[d_str][p.code] = r.quantity_demanded

        if len(vals) < 3:
            open_qty = open_orders_by_prod.get(p.id, 0.0)
            avail_qty = fg_stock_by_prod.get(p.id, 0.0)
            forecasts.append(
                ProductDemandForecast(
                    product_code=p.code,
                    product_name=p.name,
                    unit=p.unit,
                    storage_condition=p.storage_condition,
                    avg_daily_demand=None,
                    std_daily_demand=None,
                    forecast_7d_total=None,
                    forecast_horizon_total=None,
                    stock_coverage_days=None,
                    forecast_lower_7d=None,
                    forecast_upper_7d=None,
                    open_order_units=round(open_qty, 2),
                    available_stock_units=round(avail_qty, 2),
                    stockout_risk="HIGH" if open_qty > avail_qty else "LOW",
                    anomalies_detected=0,
                    insufficient_history=True,
                )
            )
            continue

        # Exponential smoothing + rolling mean blend (alpha=0.3)
        mean_val = sum(vals) / len(vals)
        variance = sum((v - mean_val) ** 2 for v in vals) / max(1, len(vals) - 1)
        std_val = math.sqrt(variance)

        ema = vals[0]
        for v in vals[1:]:
            ema = 0.3 * v + 0.7 * ema
        blended_daily = 0.5 * mean_val + 0.5 * ema

        anomalies = sum(1 for v in vals if std_val > 1e-6 and abs(v - mean_val) > 2.0 * std_val)
        forecast_total = blended_daily * horizon_days
        forecast_7d_total = blended_daily * 7
        band = 1.96 * std_val * math.sqrt(7)

        open_qty = open_orders_by_prod.get(p.id, 0.0)
        avail_qty = fg_stock_by_prod.get(p.id, 0.0)
        if avail_qty < open_qty * 0.6:
            risk = "HIGH"
        elif avail_qty < open_qty:
            risk = "MEDIUM"
        else:
            risk = "LOW"

        forecasts.append(
            ProductDemandForecast(
                product_code=p.code,
                product_name=p.name,
                unit=p.unit,
                storage_condition=p.storage_condition,
                avg_daily_demand=round(blended_daily, 2),
                std_daily_demand=round(std_val, 2),
                forecast_7d_total=round(forecast_7d_total, 2),
                forecast_horizon_total=round(forecast_total, 2),
                stock_coverage_days=(
                    round(avail_qty / blended_daily, 2) if blended_daily > 0 else None
                ),
                forecast_lower_7d=round(max(0.0, forecast_7d_total - band), 2),
                forecast_upper_7d=round(forecast_7d_total + band, 2),
                open_order_units=round(open_qty, 2),
                available_stock_units=round(avail_qty, 2),
                stockout_risk=risk,  # type: ignore[arg-type]
                anomalies_detected=anomalies,
                insufficient_history=False,
            )
        )

    series_sorted = [history_series_by_date[k] for k in sorted(history_series_by_date.keys())]
    return DemandAnalysisResponse(
        is_simulated=data_classification == "simulated",
        data_classification=data_classification,
        horizon_days=horizon_days,
        products=forecasts,
        history_series=series_sorted,
    )
