"""Data integration and operational inspection API endpoints."""

from io import BytesIO
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.paths import get_data_directory
from app.models.master_data import ProductionLine, Product, RawMaterial, Supplier, SupplierProductOffer, Warehouse
from app.models.operations import CustomerOrder, DataImportLog, InventoryBatch, SupplierDeliveryHistory
from app.schemas.data import (
    BulkImportResponse,
    CustomerOrderRead,
    DatasetSummaryResponse,
    ImportDatasetResult,
    ImportLogRead,
    InventoryBatchRead,
    ProductRead,
    ProductionLineRead,
    RawMaterialRead,
    SupplierRead,
    SupplierProductOfferRead,
    SupplierDeliveryHistoryRead,
    WarehouseRead,
)
from app.services.data_import import (
    _sha256_bytes,
    get_dataset_summary,
    import_synthetic_directory,
    validate_and_import_dataframe,
)

router = APIRouter(prefix="/api/v1/data", tags=["data"])

DEFAULT_SYNTHETIC_DIR = get_data_directory() / "synthetic"


@router.get("/summary", response_model=DatasetSummaryResponse)
def dataset_summary(db: Session = Depends(get_db)) -> DatasetSummaryResponse:
    settings = get_settings()
    return get_dataset_summary(db, simulated_mode=settings.simulated_mode)


@router.post("/import/synthetic", response_model=BulkImportResponse)
def import_synthetic_dataset(db: Session = Depends(get_db)) -> BulkImportResponse:
    if not DEFAULT_SYNTHETIC_DIR.exists():
        raise HTTPException(status_code=404, detail="Synthetic dataset directory not found.")
    return import_synthetic_directory(db, DEFAULT_SYNTHETIC_DIR, reset_existing=True)


@router.post("/import/csv/{dataset_name}", response_model=ImportDatasetResult)
async def upload_csv_dataset(
    dataset_name: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ImportDatasetResult:
    raw = await file.read()
    try:
        df = pd.read_csv(BytesIO(raw))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV file: {exc}") from exc

    result = validate_and_import_dataframe(
        db=db,
        dataset_name=dataset_name,
        df=df,
        filename=file.filename or f"{dataset_name}.csv",
        checksum=_sha256_bytes(raw),
    )
    if result.status == "FAILED":
        raise HTTPException(status_code=422, detail=result.model_dump())
    return result


@router.get("/import/logs", response_model=list[ImportLogRead])
def list_import_logs(db: Session = Depends(get_db)) -> list[DataImportLog]:
    return list(db.scalars(select(DataImportLog).order_by(DataImportLog.id.desc()).limit(50)).all())


@router.get("/products", response_model=list[ProductRead])
def list_products(db: Session = Depends(get_db)) -> list[Product]:
    return list(db.scalars(select(Product).order_by(Product.code)).all())


@router.get("/raw-materials", response_model=list[RawMaterialRead])
def list_raw_materials(db: Session = Depends(get_db)) -> list[RawMaterial]:
    return list(db.scalars(select(RawMaterial).order_by(RawMaterial.code)).all())


@router.get("/suppliers", response_model=list[SupplierRead])
def list_suppliers(db: Session = Depends(get_db)) -> list[Supplier]:
    return list(db.scalars(select(Supplier).order_by(Supplier.code)).all())


@router.get("/production-lines", response_model=list[ProductionLineRead])
def list_production_lines(db: Session = Depends(get_db)) -> list[ProductionLine]:
    return list(db.scalars(select(ProductionLine).order_by(ProductionLine.code)).all())


@router.get("/warehouses", response_model=list[WarehouseRead])
def list_warehouses(db: Session = Depends(get_db)) -> list[Warehouse]:
    return list(db.scalars(select(Warehouse).order_by(Warehouse.code)).all())


@router.get("/inventory", response_model=list[InventoryBatchRead])
def list_inventory(db: Session = Depends(get_db)) -> list[InventoryBatch]:
    return list(db.scalars(select(InventoryBatch).order_by(InventoryBatch.batch_code)).all())


@router.get("/orders", response_model=list[CustomerOrderRead])
def list_orders(db: Session = Depends(get_db)) -> list[CustomerOrder]:
    return list(db.scalars(select(CustomerOrder).order_by(CustomerOrder.due_period_index, CustomerOrder.order_code)).all())


@router.get("/supplier-offers", response_model=list[SupplierProductOfferRead])
def list_supplier_product_offers(db: Session = Depends(get_db)) -> list[SupplierProductOffer]:
    return list(db.scalars(select(SupplierProductOffer).order_by(SupplierProductOffer.id)).all())


@router.get("/delivery-history", response_model=list[SupplierDeliveryHistoryRead])
def list_supplier_delivery_history(db: Session = Depends(get_db)) -> list[SupplierDeliveryHistory]:
    return list(
        db.scalars(
            select(SupplierDeliveryHistory).order_by(SupplierDeliveryHistory.ordered_date.desc())
        ).all()
    )
