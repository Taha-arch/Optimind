"""Deterministic indicators for the pharmaceutical replenishment MVP."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.master_data import Product, Supplier, SupplierProductOffer
from app.models.operations import (
    CustomerOrder,
    DemandHistory,
    InventoryBatch,
    SupplierDeliveryHistory,
)


def distribution_indicators(db: Session, as_of: date) -> dict:
    products = list(db.scalars(select(Product).order_by(Product.code)).all())
    batches = list(db.scalars(select(InventoryBatch)).all())
    orders = list(db.scalars(select(CustomerOrder)).all())
    history = list(db.scalars(select(DemandHistory)).all())

    product_items = []
    for product in products:
        available = sum(
            batch.quantity - batch.reserved_quantity
            for batch in batches
            if batch.product_id == product.id
            and batch.status == "AVAILABLE"
            and batch.quantity - batch.reserved_quantity >= 0
        )
        open_orders = sum(
            order.quantity
            for order in orders
            if order.product_id == product.id and order.status == "OPEN"
        )
        horizon_average = open_orders / 14.0 if open_orders else 0.0
        recent_history = [
            row.quantity_demanded
            for row in history
            if row.product_id == product.id
            and row.history_date >= as_of.fromordinal(as_of.toordinal() - 14)
        ]
        if recent_history:
            demand_rate = sum(recent_history) / 14.0
        elif horizon_average > 0:
            demand_rate = horizon_average
        else:
            demand_rate = None
        stock_cover = (
            round(available / demand_rate, 2) if demand_rate and demand_rate > 0 else None
        )

        eligible_history = sorted(
            (row.history_date, row.quantity_demanded)
            for row in history
            if row.product_id == product.id
        )
        demand_decline = None
        if len(eligible_history) >= 14:
            midpoint = len(eligible_history) // 2
            prior = sum(value for _, value in eligible_history[:midpoint])
            recent = sum(value for _, value in eligible_history[midpoint:])
            prior_daily = prior / max(midpoint, 1)
            recent_daily = recent / max(len(eligible_history) - midpoint, 1)
            if prior_daily > 0:
                demand_decline = round((recent_daily - prior_daily) / prior_daily * 100.0, 2)

        lots = []
        for batch in sorted(
            (
                batch
                for batch in batches
                if batch.product_id == product.id
            ),
            key=lambda item: item.expiration_date,
        ):
            elapsed = max(0, (as_of - (batch.production_date or batch.received_date)).days)
            age_pct = round(min(100.0, elapsed / product.shelf_life_days * 100.0), 2)
            lots.append(
                {
                    "batch_code": batch.batch_code,
                    "available_quantity": batch.quantity - batch.reserved_quantity,
                    "expiry_date": batch.expiration_date.isoformat(),
                    "days_until_expiry": (batch.expiration_date - as_of).days,
                    "age_pct_shelf_life": age_pct,
                    "quality_status": batch.status,
                }
            )
        product_items.append(
            {
                "product_code": product.code,
                "available_quantity": available,
                "open_order_quantity": open_orders,
                "stock_cover_days": stock_cover,
                "demand_decline_pct": demand_decline,
                "lots": lots,
            }
        )

    suppliers = []
    for supplier in db.scalars(select(Supplier).order_by(Supplier.code)).all():
        deliveries = list(
            db.scalars(
                select(SupplierDeliveryHistory).where(
                    SupplierDeliveryHistory.supplier_id == supplier.id
                )
            ).all()
        )
        if deliveries:
            late_count = sum(
                1
                for delivery in deliveries
                if delivery.delivery_status == "LATE"
                or (delivery.actual_delivery_date and delivery.actual_delivery_date > delivery.expected_delivery_date)
            )
            late_rate = round(late_count / len(deliveries) * 100.0, 2)
            ordered = sum(delivery.ordered_quantity for delivery in deliveries)
            confirmed = sum(delivery.confirmed_quantity for delivery in deliveries)
            unconfirmed = round((ordered - confirmed) / ordered * 100.0, 2) if ordered > 0 else 0.0
            gaps = []
            for delivery in deliveries:
                if delivery.actual_delivery_date:
                    observed = (delivery.actual_delivery_date - delivery.ordered_date).days
                    gaps.append(observed)
            observed_lead_time = (
                round(sum(gaps) / len(gaps), 2) if gaps else None
            )
            offers = list(
                db.scalars(
                    select(SupplierProductOffer).where(
                        SupplierProductOffer.supplier_id == supplier.id,
                        SupplierProductOffer.active.is_(True),
                    )
                ).all()
            )
            agreed_lead_time = (
                round(sum(offer.lead_time_days for offer in offers) / len(offers), 2)
                if offers
                else supplier.payment_terms_days
            )
            lead_time_gap = (
                round(observed_lead_time - agreed_lead_time, 2)
                if observed_lead_time is not None
                else None
            )
        else:
            late_rate = round((1.0 - supplier.on_time_rate) * 100.0, 2)
            unconfirmed = None
            lead_time_gap = None
        suppliers.append(
            {
                "supplier_code": supplier.code,
                "late_delivery_rate_pct": late_rate,
                "unconfirmed_qty_pct": unconfirmed,
                "lead_time_gap_days": lead_time_gap,
                "indicator_source": "historical_deliveries" if deliveries else "supplier_profile",
            }
        )

    return {
        "as_of": as_of.isoformat(),
        "is_simulated": True,
        "data_source": "synthetic_v1",
        "products": product_items,
        "suppliers": suppliers,
    }
