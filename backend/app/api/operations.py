"""Operational domain inspection endpoints (KPIs, demand, procurement, production, inventory)."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.master_data import (
    LineCapability,
    ProductionLine,
    Product,
    RawMaterial,
    StorageZone,
    Supplier,
    SupplierMaterial,
    Warehouse,
)
from app.models.operations import InventoryBatch, PurchaseOrder
from app.schemas.optimization import DemandAnalysisResponse, OperationalKPIResponse
from app.services.data_quality import classify_data_sources
from app.services.demand_service import analyze_demand_from_db
from app.services.kpi_service import compute_operational_kpis
from app.services.mvp_indicator_service import distribution_indicators

router = APIRouter(prefix="/api/v1/operations", tags=["operations"])


@router.get("/indicators")
def get_mvp_indicators(as_of: date | None = None, db: Session = Depends(get_db)) -> dict:
    return distribution_indicators(db, as_of or date.today())


def _validate_date_range(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")


@router.get("/kpis", response_model=OperationalKPIResponse)
def get_kpis(
    horizon_days: int = Query(default=7, ge=1, le=30),
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
) -> OperationalKPIResponse:
    _validate_date_range(start_date, end_date)
    return compute_operational_kpis(
        db,
        horizon_days=horizon_days,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/demand", response_model=DemandAnalysisResponse)
def get_demand_analysis(
    horizon_days: int = Query(default=7, ge=1, le=30),
    product_code: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
) -> DemandAnalysisResponse:
    _validate_date_range(start_date, end_date)
    return analyze_demand_from_db(
        db,
        horizon_days=horizon_days,
        product_code_filter=product_code,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/procurement")
def get_procurement_overview(db: Session = Depends(get_db)) -> dict:
    suppliers = {s.id: s for s in db.scalars(select(Supplier)).all()}
    materials = {m.id: m for m in db.scalars(select(RawMaterial)).all()}
    contracts = list(db.scalars(select(SupplierMaterial)).all())
    pos = list(db.scalars(select(PurchaseOrder)).all())
    records = [*suppliers.values(), *materials.values(), *contracts, *pos]
    classification = classify_data_sources(record.is_simulated for record in records)
    return {
        "is_simulated": classification == "simulated",
        "data_classification": classification,
        "contracts": [
            {
                "supplier_code": suppliers[c.supplier_id].code,
                "supplier_name": suppliers[c.supplier_id].name,
                "region": suppliers[c.supplier_id].region,
                "reliability_score": suppliers[c.supplier_id].reliability_score,
                "raw_material_code": materials[c.raw_material_id].code,
                "raw_material_name": materials[c.raw_material_id].name,
                "unit": materials[c.raw_material_id].unit,
                "unit_price": c.unit_price,
                "lead_time_days": c.lead_time_days,
                "moq": c.moq,
                "max_daily_capacity": c.max_daily_capacity,
                "is_preferred": c.is_preferred,
            }
            for c in contracts
        ],
        "in_transit_pos": [
            {
                "po_code": po.po_code,
                "supplier_code": suppliers[po.supplier_id].code,
                "raw_material_code": materials[po.raw_material_id].code,
                "quantity": po.quantity,
                "unit_price": po.unit_price,
                "expected_arrival_period_index": po.expected_arrival_period_index,
                "status": po.status,
            }
            for po in pos
        ],
    }


@router.get("/production")
def get_production_overview(db: Session = Depends(get_db)) -> dict:
    lines = {l.id: l for l in db.scalars(select(ProductionLine).order_by(ProductionLine.code)).all()}
    products = {p.id: p for p in db.scalars(select(Product)).all()}
    caps = list(db.scalars(select(LineCapability)).all())
    classification = classify_data_sources(
        record.is_simulated
        for record in [*lines.values(), *products.values(), *caps]
    )
    return {
        "is_simulated": classification == "simulated",
        "data_classification": classification,
        "lines": [
            {
                "code": l.code,
                "name": l.name,
                "line_type": l.line_type,
                "regular_hours_per_day": l.regular_hours_per_day,
                "max_overtime_hours_per_day": l.max_overtime_hours_per_day,
                "overtime_cost_per_hour": l.overtime_cost_per_hour,
                "is_active": l.is_active,
            }
            for l in lines.values()
        ],
        "capabilities": [
            {
                "line_code": lines[c.line_id].code,
                "product_code": products[c.product_id].code,
                "product_name": products[c.product_id].name,
                "production_rate_per_hour": c.production_rate_per_hour,
                "production_cost_per_unit": c.production_cost_per_unit,
                "setup_cost": c.setup_cost,
            }
            for c in caps
        ],
    }


@router.get("/inventory")
def get_inventory_overview(db: Session = Depends(get_db)) -> dict:
    whs = {w.id: w for w in db.scalars(select(Warehouse).order_by(Warehouse.code)).all()}
    zones = list(db.scalars(select(StorageZone)).all())
    products = {p.id: p for p in db.scalars(select(Product)).all()}
    materials = {m.id: m for m in db.scalars(select(RawMaterial)).all()}
    batches = list(db.scalars(select(InventoryBatch).order_by(InventoryBatch.days_until_expiry)).all())
    classification = classify_data_sources(
        record.is_simulated
        for record in [
            *whs.values(),
            *zones,
            *products.values(),
            *materials.values(),
            *batches,
        ]
    )

    used_by_zone: dict[int, float] = {}
    batch_items = []
    for b in batches:
        item_code = products[b.product_id].code if b.product_id else materials[b.raw_material_id].code  # type: ignore[index]
        item_name = products[b.product_id].name if b.product_id else materials[b.raw_material_id].name  # type: ignore[index]
        vol_unit = (
            products[b.product_id].volume_per_unit if b.product_id else materials[b.raw_material_id].volume_per_unit  # type: ignore[index]
        )
        if b.status == "AVAILABLE" and b.days_until_expiry >= 0:
            used_by_zone[b.storage_zone_id] = used_by_zone.get(b.storage_zone_id, 0.0) + b.quantity * vol_unit
        batch_items.append(
            {
                "batch_code": b.batch_code,
                "item_type": b.item_type,
                "item_code": item_code,
                "item_name": item_name,
                "warehouse_code": whs[b.warehouse_id].code,
                "quantity": b.quantity,
                "unit": b.unit,
                "expiration_date": b.expiration_date.isoformat(),
                "days_until_expiry": b.days_until_expiry,
                "storage_condition": b.storage_condition,
                "status": b.status,
            }
        )

    return {
        "is_simulated": classification == "simulated",
        "data_classification": classification,
        "zones": [
            {
                "warehouse_code": whs[z.warehouse_id].code,
                "warehouse_name": whs[z.warehouse_id].name,
                "zone_code": z.code,
                "storage_condition": z.storage_condition,
                "capacity_volume": z.capacity_volume,
                "used_volume": round(used_by_zone.get(z.id, 0.0), 2),
                "utilization_pct": round((used_by_zone.get(z.id, 0.0) / z.capacity_volume * 100.0) if z.capacity_volume > 0 else 0.0, 2),
            }
            for z in zones
        ],
        "batches": batch_items,
    }
