"""CSV validation, normalization, relational integrity checks, and PostgreSQL import service."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path
from typing import Callable

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.master_data import (
    BOMItem,
    LineCapability,
    ProductionLine,
    Product,
    RawMaterial,
    StorageZone,
    Supplier,
    SupplierMaterial,
    SupplierProductOffer,
    Warehouse,
)
from app.models.operations import (
    CompanyBudget,
    CustomerOrder,
    DataImportLog,
    DemandHistory,
    InventoryBatch,
    PlanningPeriod,
    PurchaseOrder,
    SupplierDeliveryHistory,
)
from app.schemas.data import BulkImportResponse, DatasetSummaryResponse, ImportDatasetResult

logger = get_logger("optimind.data_import")

VALID_STORAGE_CONDITIONS = {"AMBIENT", "COLD"}
VALID_MATERIAL_TYPES = {"API", "EXCIPIENT", "PACKAGING"}
VALID_PRIORITIES = {"CRITICAL", "HIGH", "STANDARD"}
VALID_ITEM_TYPES = {"PRODUCT", "RAW_MATERIAL"}

# Strict dependency order for loading interconnected datasets
DATASET_LOAD_ORDER: list[tuple[str, str]] = [
    ("products", "products.csv"),
    ("raw_materials", "raw_materials.csv"),
    ("suppliers", "suppliers.csv"),
    ("production_lines", "production_lines.csv"),
    ("warehouses", "warehouses.csv"),
    ("storage_zones", "storage_zones.csv"),
    ("planning_periods", "planning_periods.csv"),
    ("company_budgets", "company_budgets.csv"),
    ("bom_items", "bom_items.csv"),
    ("supplier_materials", "supplier_materials.csv"),
    ("supplier_product_offers", "supplier_product_offers.csv"),
    ("line_capabilities", "line_capabilities.csv"),
    ("inventory_batches", "inventory_batches.csv"),
    ("customer_orders", "customer_orders.csv"),
    ("purchase_orders", "purchase_orders.csv"),
    ("supplier_delivery_history", "supplier_delivery_history.csv"),
    ("demand_history", "demand_history.csv"),
]

REQUIRED_COLUMNS: dict[str, set[str]] = {
    "products": {
        "code", "name", "category", "unit", "storage_condition",
        "volume_per_unit", "shelf_life_days", "holding_cost_per_unit",
        "waste_cost_per_unit", "selling_price",
    },
    "raw_materials": {
        "code", "name", "material_type", "unit", "storage_condition",
        "volume_per_unit", "shelf_life_days", "holding_cost_per_unit",
        "waste_cost_per_unit", "standard_cost",
    },
    "suppliers": {"code", "name", "region", "reliability_score", "on_time_rate", "payment_terms_days", "is_active"},
    "production_lines": {
        "code", "name", "line_type", "regular_hours_per_day",
        "max_overtime_hours_per_day", "overtime_cost_per_hour", "is_active",
    },
    "warehouses": {"code", "name", "location", "transport_cost_per_unit"},
    "storage_zones": {"warehouse_code", "code", "storage_condition", "capacity_volume"},
    "planning_periods": {"period_index", "period_date", "label"},
    "company_budgets": {"code", "total_purchasing_budget", "currency", "horizon_days"},
    "bom_items": {"product_code", "raw_material_code", "quantity_per_unit", "unit"},
    "supplier_materials": {
        "supplier_code", "raw_material_code", "unit_price",
        "lead_time_days", "moq", "max_daily_capacity", "is_preferred",
    },
    "supplier_product_offers": {
        "supplier_code", "product_code", "unit_purchase_price",
        "lead_time_days", "minimum_order_quantity", "maximum_available_quantity",
        "order_multiple", "active",
    },
    "line_capabilities": {
        "line_code", "product_code", "production_rate_per_hour",
        "production_cost_per_unit", "setup_cost",
    },
    "inventory_batches": {
        "batch_code", "item_type", "warehouse_code", "storage_zone_code",
        "quantity", "unit", "received_date", "expiration_date",
        "days_until_expiry", "storage_condition", "status",
    },
    "customer_orders": {
        "order_code", "customer_name", "product_code", "quantity", "order_date",
        "due_period_index", "priority", "backorder_penalty_per_unit", "allow_partial", "status",
    },
    "purchase_orders": {
        "po_code", "supplier_code", "raw_material_code", "quantity",
        "unit_price", "order_period_index", "expected_arrival_period_index", "status",
    },
    "supplier_delivery_history": {
        "delivery_code", "supplier_code", "product_code", "raw_material_code",
        "ordered_quantity", "confirmed_quantity", "ordered_date",
        "expected_delivery_date", "actual_delivery_date", "delivery_status", "delay_days",
    },
    "demand_history": {"product_code", "history_date", "quantity_demanded", "quantity_fulfilled"},
}


def _norm_code(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip().upper()


def _norm_unit(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip().lower()


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _clear_operational_tables(db: Session) -> None:
    """Clear operational and master tables in reverse dependency order before fresh reload."""
    for model in (
        SupplierDeliveryHistory,
        DemandHistory,
        PurchaseOrder,
        CustomerOrder,
        InventoryBatch,
        SupplierProductOffer,
        LineCapability,
        SupplierMaterial,
        BOMItem,
        CompanyBudget,
        PlanningPeriod,
        StorageZone,
        Warehouse,
        ProductionLine,
        Supplier,
        RawMaterial,
        Product,
    ):
        db.execute(delete(model))
    db.flush()


def validate_and_import_dataframe(
    db: Session,
    dataset_name: str,
    df: pd.DataFrame,
    filename: str,
    checksum: str,
) -> ImportDatasetResult:
    """Validate columns, bounds, units, and foreign keys for one dataset and persist it."""
    if dataset_name not in REQUIRED_COLUMNS:
        return ImportDatasetResult(
            dataset_name=dataset_name,
            filename=filename,
            row_count=0,
            status="FAILED",
            checksum=checksum,
            validation_errors=[f"Unknown dataset '{dataset_name}'."],
        )

    missing_cols = REQUIRED_COLUMNS[dataset_name] - set(df.columns)
    if missing_cols:
        err = f"Missing required columns: {sorted(missing_cols)}"
        db.add(
            DataImportLog(
                dataset_name=dataset_name,
                filename=filename,
                row_count=len(df),
                status="FAILED",
                checksum=checksum,
                validation_errors=[err],
                is_simulated=True,
            )
        )
        db.commit()
        return ImportDatasetResult(
            dataset_name=dataset_name,
            filename=filename,
            row_count=len(df),
            status="FAILED",
            checksum=checksum,
            validation_errors=[err],
        )

    errors: list[str] = []
    handlers: dict[str, Callable[[Session, pd.DataFrame, list[str]], None]] = {
        "products": _import_products,
        "raw_materials": _import_raw_materials,
        "suppliers": _import_suppliers,
        "production_lines": _import_production_lines,
        "warehouses": _import_warehouses,
        "storage_zones": _import_storage_zones,
        "planning_periods": _import_planning_periods,
        "company_budgets": _import_company_budgets,
        "bom_items": _import_bom_items,
        "supplier_materials": _import_supplier_materials,
        "supplier_product_offers": _import_supplier_product_offers,
        "line_capabilities": _import_line_capabilities,
        "inventory_batches": _import_inventory_batches,
        "customer_orders": _import_customer_orders,
        "purchase_orders": _import_purchase_orders,
        "supplier_delivery_history": _import_supplier_delivery_history,
        "demand_history": _import_demand_history,
    }

    handlers[dataset_name](db, df, errors)

    if errors:
        db.rollback()
        db.add(
            DataImportLog(
                dataset_name=dataset_name,
                filename=filename,
                row_count=len(df),
                status="FAILED",
                checksum=checksum,
                validation_errors=errors[:25],
                is_simulated=True,
            )
        )
        db.commit()
        return ImportDatasetResult(
            dataset_name=dataset_name,
            filename=filename,
            row_count=len(df),
            status="FAILED",
            checksum=checksum,
            validation_errors=errors,
        )

    db.add(
        DataImportLog(
            dataset_name=dataset_name,
            filename=filename,
            row_count=len(df),
            status="IMPORTED",
            checksum=checksum,
            validation_errors=[],
            is_simulated=True,
        )
    )
    db.commit()
    return ImportDatasetResult(
        dataset_name=dataset_name,
        filename=filename,
        row_count=len(df),
        status="IMPORTED",
        checksum=checksum,
        validation_errors=[],
    )


def _import_products(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    seen_codes: set[str] = set()
    for idx, row in df.iterrows():
        code = _norm_code(row["code"])
        cond = _norm_code(row["storage_condition"])
        if not code or code in seen_codes:
            errors.append(f"Row {idx}: duplicate or empty product code '{code}'.")
            continue
        seen_codes.add(code)
        if cond not in VALID_STORAGE_CONDITIONS:
            errors.append(f"Row {idx}: invalid storage_condition '{cond}'.")
            continue
        vol = float(row["volume_per_unit"])
        sl = int(row["shelf_life_days"])
        if vol <= 0 or sl <= 0 or float(row["selling_price"]) < 0:
            errors.append(f"Row {idx}: invalid non-positive numeric bounds for product '{code}'.")
            continue
        db.add(
            Product(
                code=code,
                name=str(row["name"]).strip(),
                category=str(row["category"]).strip(),
                unit=_norm_unit(row["unit"]),
                storage_condition=cond,
                volume_per_unit=vol,
                shelf_life_days=sl,
                holding_cost_per_unit=float(row["holding_cost_per_unit"]),
                waste_cost_per_unit=float(row["waste_cost_per_unit"]),
                selling_price=float(row["selling_price"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_raw_materials(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    seen: set[str] = set()
    for idx, row in df.iterrows():
        code = _norm_code(row["code"])
        mtype = _norm_code(row["material_type"])
        cond = _norm_code(row["storage_condition"])
        if not code or code in seen:
            errors.append(f"Row {idx}: duplicate or empty raw material code '{code}'.")
            continue
        seen.add(code)
        if mtype not in VALID_MATERIAL_TYPES or cond not in VALID_STORAGE_CONDITIONS:
            errors.append(f"Row {idx}: invalid type/condition for '{code}'.")
            continue
        vol = float(row["volume_per_unit"])
        sl = int(row["shelf_life_days"])
        if vol <= 0 or sl <= 0 or float(row["standard_cost"]) < 0:
            errors.append(f"Row {idx}: invalid numeric bounds for '{code}'.")
            continue
        db.add(
            RawMaterial(
                code=code,
                name=str(row["name"]).strip(),
                material_type=mtype,
                unit=_norm_unit(row["unit"]),
                storage_condition=cond,
                volume_per_unit=vol,
                shelf_life_days=sl,
                holding_cost_per_unit=float(row["holding_cost_per_unit"]),
                waste_cost_per_unit=float(row["waste_cost_per_unit"]),
                standard_cost=float(row["standard_cost"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_suppliers(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    seen: set[str] = set()
    for idx, row in df.iterrows():
        code = _norm_code(row["code"])
        if not code or code in seen:
            errors.append(f"Row {idx}: duplicate or empty supplier code '{code}'.")
            continue
        seen.add(code)
        rel = float(row["reliability_score"])
        otr = float(row["on_time_rate"])
        if not (0.0 <= rel <= 1.0 and 0.0 <= otr <= 1.0):
            errors.append(f"Row {idx}: reliability/on_time_rate out of [0,1] for '{code}'.")
            continue
        db.add(
            Supplier(
                code=code,
                name=str(row["name"]).strip(),
                region=str(row["region"]).strip(),
                reliability_score=rel,
                on_time_rate=otr,
                payment_terms_days=int(row["payment_terms_days"]),
                is_active=_parse_bool(row["is_active"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_production_lines(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    seen: set[str] = set()
    for idx, row in df.iterrows():
        code = _norm_code(row["code"])
        if not code or code in seen:
            errors.append(f"Row {idx}: duplicate or empty line code '{code}'.")
            continue
        seen.add(code)
        reg = float(row["regular_hours_per_day"])
        ot = float(row["max_overtime_hours_per_day"])
        if reg < 0 or ot < 0 or float(row["overtime_cost_per_hour"]) < 0:
            errors.append(f"Row {idx}: negative hours/cost for line '{code}'.")
            continue
        db.add(
            ProductionLine(
                code=code,
                name=str(row["name"]).strip(),
                line_type=str(row["line_type"]).strip(),
                regular_hours_per_day=reg,
                max_overtime_hours_per_day=ot,
                overtime_cost_per_hour=float(row["overtime_cost_per_hour"]),
                is_active=_parse_bool(row["is_active"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_warehouses(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    seen: set[str] = set()
    for idx, row in df.iterrows():
        code = _norm_code(row["code"])
        if not code or code in seen:
            errors.append(f"Row {idx}: duplicate or empty warehouse code '{code}'.")
            continue
        seen.add(code)
        tc = float(row["transport_cost_per_unit"])
        if tc < 0:
            errors.append(f"Row {idx}: negative transport cost for '{code}'.")
            continue
        db.add(
            Warehouse(
                code=code,
                name=str(row["name"]).strip(),
                location=str(row["location"]).strip(),
                transport_cost_per_unit=tc,
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_storage_zones(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    wh_map = {w.code: w.id for w in db.scalars(select(Warehouse)).all()}
    for idx, row in df.iterrows():
        wcode = _norm_code(row["warehouse_code"])
        zcode = _norm_code(row["code"])
        cond = _norm_code(row["storage_condition"])
        if wcode not in wh_map:
            errors.append(f"Row {idx}: unknown warehouse_code '{wcode}'.")
            continue
        if cond not in VALID_STORAGE_CONDITIONS:
            errors.append(f"Row {idx}: invalid storage_condition '{cond}'.")
            continue
        cap = float(row["capacity_volume"])
        if cap <= 0:
            errors.append(f"Row {idx}: capacity_volume must be > 0 for '{zcode}'.")
            continue
        db.add(
            StorageZone(
                warehouse_id=wh_map[wcode],
                code=zcode,
                storage_condition=cond,
                capacity_volume=cap,
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_planning_periods(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    seen_idx: set[int] = set()
    for idx, row in df.iterrows():
        p_idx = int(row["period_index"])
        if p_idx < 0 or p_idx in seen_idx:
            errors.append(f"Row {idx}: invalid or duplicate period_index '{p_idx}'.")
            continue
        seen_idx.add(p_idx)
        db.add(
            PlanningPeriod(
                period_index=p_idx,
                period_date=date.fromisoformat(str(row["period_date"]).strip()),
                label=str(row["label"]).strip(),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_company_budgets(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    for idx, row in df.iterrows():
        budget = float(row["total_purchasing_budget"])
        horizon = int(row["horizon_days"])
        if budget <= 0 or horizon <= 0:
            errors.append(f"Row {idx}: budget and horizon_days must be > 0.")
            continue
        db.add(
            CompanyBudget(
                code=_norm_code(row["code"]),
                total_purchasing_budget=budget,
                currency=str(row["currency"]).strip().upper(),
                horizon_days=horizon,
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_bom_items(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    prod_map = {p.code: p for p in db.scalars(select(Product)).all()}
    mat_map = {m.code: m for m in db.scalars(select(RawMaterial)).all()}
    for idx, row in df.iterrows():
        pcode = _norm_code(row["product_code"])
        mcode = _norm_code(row["raw_material_code"])
        unit = _norm_unit(row["unit"])
        qty = float(row["quantity_per_unit"])
        if pcode not in prod_map or mcode not in mat_map:
            errors.append(f"Row {idx}: invalid BOM reference ({pcode}, {mcode}).")
            continue
        if qty <= 0:
            errors.append(f"Row {idx}: quantity_per_unit must be > 0.")
            continue
        if unit != mat_map[mcode].unit:
            errors.append(
                f"Row {idx}: BOM unit '{unit}' does not match material unit '{mat_map[mcode].unit}' for {mcode}."
            )
            continue
        db.add(
            BOMItem(
                product_id=prod_map[pcode].id,
                raw_material_id=mat_map[mcode].id,
                quantity_per_unit=qty,
                unit=unit,
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_supplier_materials(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    sup_map = {s.code: s.id for s in db.scalars(select(Supplier)).all()}
    mat_map = {m.code: m.id for m in db.scalars(select(RawMaterial)).all()}
    for idx, row in df.iterrows():
        scode = _norm_code(row["supplier_code"])
        mcode = _norm_code(row["raw_material_code"])
        if scode not in sup_map or mcode not in mat_map:
            errors.append(f"Row {idx}: invalid supplier_material reference ({scode}, {mcode}).")
            continue
        price = float(row["unit_price"])
        lt = int(row["lead_time_days"])
        moq = float(row["moq"])
        cap = float(row["max_daily_capacity"])
        if price <= 0 or lt < 0 or moq < 0 or cap < moq:
            errors.append(f"Row {idx}: invalid contract terms for ({scode}, {mcode}).")
            continue
        db.add(
            SupplierMaterial(
                supplier_id=sup_map[scode],
                raw_material_id=mat_map[mcode],
                unit_price=price,
                lead_time_days=lt,
                moq=moq,
                max_daily_capacity=cap,
                is_preferred=_parse_bool(row["is_preferred"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_line_capabilities(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    line_map = {l.code: l.id for l in db.scalars(select(ProductionLine)).all()}
    prod_map = {p.code: p.id for p in db.scalars(select(Product)).all()}
    for idx, row in df.iterrows():
        lcode = _norm_code(row["line_code"])
        pcode = _norm_code(row["product_code"])
        if lcode not in line_map or pcode not in prod_map:
            errors.append(f"Row {idx}: invalid line_capability reference ({lcode}, {pcode}).")
            continue
        rate = float(row["production_rate_per_hour"])
        pcost = float(row["production_cost_per_unit"])
        scost = float(row["setup_cost"])
        if rate <= 0 or pcost < 0 or scost < 0:
            errors.append(f"Row {idx}: invalid rate/costs for ({lcode}, {pcode}).")
            continue
        db.add(
            LineCapability(
                line_id=line_map[lcode],
                product_id=prod_map[pcode],
                production_rate_per_hour=rate,
                production_cost_per_unit=pcost,
                setup_cost=scost,
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_inventory_batches(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    prod_map = {p.code: p for p in db.scalars(select(Product)).all()}
    mat_map = {m.code: m for m in db.scalars(select(RawMaterial)).all()}
    wh_map = {w.code: w.id for w in db.scalars(select(Warehouse)).all()}
    zone_map = {z.code: z for z in db.scalars(select(StorageZone)).all()}

    for idx, row in df.iterrows():
        itype = _norm_code(row["item_type"])
        wcode = _norm_code(row["warehouse_code"])
        zcode = _norm_code(row["storage_zone_code"])
        cond = _norm_code(row["storage_condition"])
        unit = _norm_unit(row["unit"])
        qty = float(row["quantity"])

        if itype not in VALID_ITEM_TYPES or wcode not in wh_map or zcode not in zone_map:
            errors.append(f"Row {idx}: invalid inventory batch type/warehouse/zone.")
            continue
        zone = zone_map[zcode]
        if zone.warehouse_id != wh_map[wcode]:
            errors.append(f"Row {idx}: zone '{zcode}' does not belong to warehouse '{wcode}'.")
            continue
        if zone.storage_condition != cond:
            errors.append(
                f"Row {idx}: storage condition '{cond}' incompatible with zone '{zcode}' ({zone.storage_condition})."
            )
            continue
        if qty < 0:
            errors.append(f"Row {idx}: negative batch quantity.")
            continue

        rec_date = date.fromisoformat(str(row["received_date"]).strip())
        exp_date = date.fromisoformat(str(row["expiration_date"]).strip())
        if exp_date < rec_date:
            errors.append(f"Row {idx}: expiration_date precedes received_date.")
            continue

        prod_id = None
        mat_id = None
        if itype == "PRODUCT":
            pcode = _norm_code(row.get("product_code"))
            if pcode not in prod_map:
                errors.append(f"Row {idx}: unknown product_code '{pcode}'.")
                continue
            prod = prod_map[pcode]
            if prod.storage_condition != cond or prod.unit != unit:
                errors.append(f"Row {idx}: product condition/unit mismatch for '{pcode}'.")
                continue
            prod_id = prod.id
        else:
            mcode = _norm_code(row.get("raw_material_code"))
            if mcode not in mat_map:
                errors.append(f"Row {idx}: unknown raw_material_code '{mcode}'.")
                continue
            mat = mat_map[mcode]
            if mat.storage_condition != cond or mat.unit != unit:
                errors.append(f"Row {idx}: material condition/unit mismatch for '{mcode}'.")
                continue
            mat_id = mat.id

        db.add(
            InventoryBatch(
                batch_code=_norm_code(row["batch_code"]),
                item_type=itype,
                product_id=prod_id,
                raw_material_id=mat_id,
                warehouse_id=wh_map[wcode],
                storage_zone_id=zone.id,
                quantity=qty,
                unit=unit,
                received_date=rec_date,
                production_date=(
                    date.fromisoformat(str(row["production_date"]).strip())
                    if "production_date" in row.index and pd.notna(row["production_date"])
                    else rec_date
                ),
                initial_quantity=float(row["initial_quantity"]) if "initial_quantity" in row.index and pd.notna(row["initial_quantity"]) else qty,
                reserved_quantity=float(row["reserved_quantity"]) if "reserved_quantity" in row.index and pd.notna(row["reserved_quantity"]) else 0.0,
                expiration_date=exp_date,
                days_until_expiry=int(row["days_until_expiry"]),
                storage_condition=cond,
                status=_norm_code(row["status"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_customer_orders(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    prod_map = {p.code: p.id for p in db.scalars(select(Product)).all()}
    for idx, row in df.iterrows():
        pcode = _norm_code(row["product_code"])
        prio = _norm_code(row["priority"])
        if pcode not in prod_map or prio not in VALID_PRIORITIES:
            errors.append(f"Row {idx}: invalid product/priority in customer_orders.")
            continue
        qty = float(row["quantity"])
        due_idx = int(row["due_period_index"])
        if qty <= 0 or due_idx < 0:
            errors.append(f"Row {idx}: invalid quantity/due_period_index in customer_orders.")
            continue
        db.add(
            CustomerOrder(
                order_code=_norm_code(row["order_code"]),
                customer_name=str(row["customer_name"]).strip(),
                product_id=prod_map[pcode],
                quantity=qty,
                order_date=date.fromisoformat(str(row["order_date"]).strip()),
                due_period_index=due_idx,
                priority=prio,
                backorder_penalty_per_unit=float(row["backorder_penalty_per_unit"]),
                allow_partial=_parse_bool(row["allow_partial"]),
                status=_norm_code(row["status"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_supplier_product_offers(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    supplier_map = {supplier.code: supplier.id for supplier in db.scalars(select(Supplier)).all()}
    product_map = {product.code: product.id for product in db.scalars(select(Product)).all()}
    for idx, row in df.iterrows():
        supplier_code = _norm_code(row["supplier_code"])
        product_code = _norm_code(row["product_code"])
        minimum = float(row["minimum_order_quantity"])
        maximum = float(row["maximum_available_quantity"])
        multiple = float(row["order_multiple"])
        if supplier_code not in supplier_map or product_code not in product_map:
            errors.append(f"Row {idx}: invalid supplier/product in supplier_product_offers.")
            continue
        if minimum < 0 or maximum < minimum or multiple <= 0:
            errors.append(f"Row {idx}: invalid MOQ/availability/multiple in supplier_product_offers.")
            continue
        db.add(
            SupplierProductOffer(
                supplier_id=supplier_map[supplier_code],
                product_id=product_map[product_code],
                unit_purchase_price=float(row["unit_purchase_price"]),
                lead_time_days=int(row["lead_time_days"]),
                minimum_order_quantity=minimum,
                maximum_available_quantity=maximum,
                order_multiple=multiple,
                active=_parse_bool(row["active"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_supplier_delivery_history(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    supplier_map = {supplier.code: supplier.id for supplier in db.scalars(select(Supplier)).all()}
    product_map = {product.code: product.id for product in db.scalars(select(Product)).all()}
    raw_map = {material.code: material.id for material in db.scalars(select(RawMaterial)).all()}
    for idx, row in df.iterrows():
        supplier_code = _norm_code(row["supplier_code"])
        product_code = _norm_code(row["product_code"])
        raw_code = _norm_code(row["raw_material_code"])
        ordered = float(row["ordered_quantity"])
        confirmed = float(row["confirmed_quantity"])
        if supplier_code not in supplier_map:
            errors.append(f"Row {idx}: invalid supplier in supplier_delivery_history.")
            continue
        if ordered < 0 or confirmed < 0 or confirmed > ordered:
            errors.append(f"Row {idx}: invalid quantities in supplier_delivery_history.")
            continue
        if product_code and product_code not in product_map:
            errors.append(f"Row {idx}: invalid product in supplier_delivery_history.")
            continue
        if raw_code and raw_code not in raw_map:
            errors.append(f"Row {idx}: invalid raw material in supplier_delivery_history.")
            continue
        ordered_date = date.fromisoformat(str(row["ordered_date"]).strip())
        expected_date = date.fromisoformat(str(row["expected_delivery_date"]).strip())
        actual_value = row["actual_delivery_date"]
        actual_date = (
            date.fromisoformat(str(actual_value).strip())
            if pd.notna(actual_value) and str(actual_value).strip()
            else None
        )
        if expected_date < ordered_date:
            errors.append(f"Row {idx}: delivery dates are inconsistent.")
            continue
        db.add(
            SupplierDeliveryHistory(
                delivery_code=_norm_code(row["delivery_code"]),
                supplier_id=supplier_map[supplier_code],
                product_id=product_map.get(product_code),
                raw_material_id=raw_map.get(raw_code),
                ordered_quantity=ordered,
                confirmed_quantity=confirmed,
                ordered_date=ordered_date,
                expected_delivery_date=expected_date,
                actual_delivery_date=actual_date,
                delivery_status=_norm_code(row["delivery_status"]),
                delay_days=int(row["delay_days"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_purchase_orders(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    sup_map = {s.code: s.id for s in db.scalars(select(Supplier)).all()}
    mat_map = {m.code: m.id for m in db.scalars(select(RawMaterial)).all()}
    for idx, row in df.iterrows():
        scode = _norm_code(row["supplier_code"])
        mcode = _norm_code(row["raw_material_code"])
        if scode not in sup_map or mcode not in mat_map:
            errors.append(f"Row {idx}: invalid supplier/material in purchase_orders.")
            continue
        qty = float(row["quantity"])
        ord_t = int(row["order_period_index"])
        arr_t = int(row["expected_arrival_period_index"])
        if qty <= 0 or arr_t < ord_t:
            errors.append(f"Row {idx}: invalid qty/arrival period in purchase_orders.")
            continue
        db.add(
            PurchaseOrder(
                po_code=_norm_code(row["po_code"]),
                supplier_id=sup_map[scode],
                raw_material_id=mat_map[mcode],
                quantity=qty,
                confirmed_quantity=float(row["confirmed_quantity"]) if "confirmed_quantity" in row.index and pd.notna(row["confirmed_quantity"]) else qty,
                unit_price=float(row["unit_price"]),
                order_period_index=ord_t,
                expected_arrival_period_index=arr_t,
                status=_norm_code(row["status"]),
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def _import_demand_history(db: Session, df: pd.DataFrame, errors: list[str]) -> None:
    prod_map = {p.code: p.id for p in db.scalars(select(Product)).all()}
    for idx, row in df.iterrows():
        pcode = _norm_code(row["product_code"])
        if pcode not in prod_map:
            errors.append(f"Row {idx}: unknown product '{pcode}' in demand_history.")
            continue
        dem = float(row["quantity_demanded"])
        ful = float(row["quantity_fulfilled"])
        if dem < 0 or ful < 0 or ful > dem + 1e-6:
            errors.append(f"Row {idx}: invalid demand/fulfilled values for '{pcode}'.")
            continue
        db.add(
            DemandHistory(
                product_id=prod_map[pcode],
                history_date=date.fromisoformat(str(row["history_date"]).strip()),
                quantity_demanded=dem,
                quantity_fulfilled=ful,
                is_simulated=True,
                data_source=str(row.get("data_source", "synthetic_v1")),
            )
        )


def import_synthetic_directory(db: Session, data_dir: Path, reset_existing: bool = True) -> BulkImportResponse:
    """Import all interconnected CSV datasets from a directory in dependency order."""
    if reset_existing:
        _clear_operational_tables(db)
        db.commit()

    results: list[ImportDatasetResult] = []
    all_ok = True
    for dataset_name, filename in DATASET_LOAD_ORDER:
        file_path = data_dir / filename
        if not file_path.exists():
            all_ok = False
            results.append(
                ImportDatasetResult(
                    dataset_name=dataset_name,
                    filename=filename,
                    row_count=0,
                    status="FAILED",
                    checksum="",
                    validation_errors=[f"File not found: {file_path}"],
                )
            )
            continue

        raw_bytes = file_path.read_bytes()
        df = pd.read_csv(file_path)
        res = validate_and_import_dataframe(
            db=db,
            dataset_name=dataset_name,
            df=df,
            filename=filename,
            checksum=_sha256_bytes(raw_bytes),
        )
        if res.status != "IMPORTED":
            all_ok = False
        results.append(res)

    logger.info("Synthetic directory import complete (all_ok=%s)", all_ok)
    return BulkImportResponse(
        status="SUCCESS" if all_ok else "PARTIAL_OR_FAILED",
        is_simulated=True,
        results=results,
    )


def get_dataset_summary(db: Session, simulated_mode: bool = True) -> DatasetSummaryResponse:
    """Return entity counts across all operational tables."""
    def _count(model) -> int:
        return int(db.scalar(select(func.count()).select_from(model)) or 0)

    return DatasetSummaryResponse(
        simulated_mode=simulated_mode,
        products=_count(Product),
        raw_materials=_count(RawMaterial),
        bom_items=_count(BOMItem),
        suppliers=_count(Supplier),
        supplier_materials=_count(SupplierMaterial),
        production_lines=_count(ProductionLine),
        line_capabilities=_count(LineCapability),
        warehouses=_count(Warehouse),
        storage_zones=_count(StorageZone),
        planning_periods=_count(PlanningPeriod),
        inventory_batches=_count(InventoryBatch),
        customer_orders=_count(CustomerOrder),
        purchase_orders=_count(PurchaseOrder),
        demand_history=_count(DemandHistory),
    )
