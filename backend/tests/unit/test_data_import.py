"""Stage 2 tests: Alembic schema migration, synthetic dataset import, and data validation."""

from pathlib import Path

import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.models.master_data import (
    BOMItem,
    LineCapability,
    ProductionLine,
    Product,
    RawMaterial,
    StorageZone,
    Supplier,
    SupplierMaterial,
    Warehouse,
)
from app.models.operations import CustomerOrder, InventoryBatch, PlanningPeriod
from app.services.data_import import (
    get_dataset_summary,
    import_synthetic_directory,
    validate_and_import_dataframe,
)
from scripts.generate_synthetic_data import generate_all

REPO_ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC_DIR = REPO_ROOT / "data" / "synthetic"
BACKEND_DIR = REPO_ROOT / "backend"


@pytest.fixture()
def db_session(tmp_path: Path):
    db_file = tmp_path / "stage2_test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_alembic_migration_creates_all_tables(tmp_path: Path, monkeypatch) -> None:
    """Verify Alembic 0001 migration upgrades cleanly on a fresh database."""
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    # Clear cached settings so alembic picks up monkeypatched URL
    from app.core.config import get_settings
    get_settings.cache_clear()

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    get_settings.cache_clear()

    expected = {
        "products", "raw_materials", "bom_items", "suppliers", "supplier_materials",
        "production_lines", "line_capabilities", "warehouses", "storage_zones",
        "planning_periods", "company_budgets", "inventory_batches",
        "customer_orders", "purchase_orders", "demand_history", "data_import_logs",
        "optimization_runs", "knowledge_documents",
        "supplier_product_offers", "supplier_delivery_history",
    }
    assert expected.issubset(tables)


def test_import_full_synthetic_dataset_and_relationships(db_session: Session) -> None:
    """Verify synthetic CSVs import cleanly, meet minimum counts, and preserve relational integrity."""
    result = import_synthetic_directory(db_session, SYNTHETIC_DIR, reset_existing=True)
    assert result.status == "SUCCESS"
    assert result.is_simulated is True
    assert all(r.status == "IMPORTED" for r in result.results)

    summary = get_dataset_summary(db_session)
    assert summary.products >= 10
    assert summary.raw_materials >= 15
    assert summary.suppliers >= 5
    assert summary.production_lines >= 3
    assert summary.warehouses >= 2
    assert summary.customer_orders >= 30
    assert summary.planning_periods >= 7

    # Verify every product has BOM items and at least one compatible line
    products = db_session.scalars(select(Product)).all()
    for p in products:
        assert p.is_simulated is True
        boms = db_session.scalars(select(BOMItem).where(BOMItem.product_id == p.id)).all()
        caps = db_session.scalars(select(LineCapability).where(LineCapability.product_id == p.id)).all()
        assert len(boms) >= 2
        assert len(caps) >= 1

    # Verify every raw material has at least one supplier contract
    materials = db_session.scalars(select(RawMaterial)).all()
    for m in materials:
        assert m.is_simulated is True
        sup_mats = db_session.scalars(
            select(SupplierMaterial).where(SupplierMaterial.raw_material_id == m.id)
        ).all()
        assert len(sup_mats) >= 1

    # Verify inventory batch storage condition matches storage zone
    batches = db_session.scalars(select(InventoryBatch)).all()
    zones = {z.id: z for z in db_session.scalars(select(StorageZone)).all()}
    for b in batches:
        assert b.storage_condition == zones[b.storage_zone_id].storage_condition


def test_validation_rejects_bad_columns_units_and_storage_mismatch(db_session: Session) -> None:
    """Verify invalid CSV columns, unit mismatches, and cold-chain violations are rejected."""
    import_synthetic_directory(db_session, SYNTHETIC_DIR, reset_existing=True)

    # 1. Missing column
    bad_cols = pd.DataFrame([{"code": "P-BAD", "name": "Bad"}])
    res_cols = validate_and_import_dataframe(db_session, "products", bad_cols, "bad.csv", "abc")
    assert res_cols.status == "FAILED"
    assert "Missing required columns" in res_cols.validation_errors[0]

    # 2. Unit mismatch in BOM (MAT-001 is kg, pass 'liters')
    bad_bom = pd.DataFrame([
        {
            "product_code": "PROD-002",
            "raw_material_code": "MAT-001",
            "quantity_per_unit": 0.5,
            "unit": "liters",
        }
    ])
    res_bom = validate_and_import_dataframe(db_session, "bom_items", bad_bom, "bad_bom.csv", "def")
    assert res_bom.status == "FAILED"
    assert any("does not match material unit" in e for e in res_bom.validation_errors)

    # 3. Storage mismatch (COLD product placed in AMBIENT zone WH01-AMB)
    bad_inv = pd.DataFrame([
        {
            "batch_code": "LOT-BAD-COLD",
            "item_type": "PRODUCT",
            "product_code": "PROD-009",
            "raw_material_code": "",
            "warehouse_code": "WH-01",
            "storage_zone_code": "WH01-AMB",
            "quantity": 10.0,
            "unit": "vial",
            "received_date": "2026-11-20",
            "expiration_date": "2027-01-20",
            "days_until_expiry": 60,
            "storage_condition": "COLD",
            "status": "AVAILABLE",
        }
    ])
    res_inv = validate_and_import_dataframe(db_session, "inventory_batches", bad_inv, "bad_inv.csv", "ghi")
    assert res_inv.status == "FAILED"
    assert any("incompatible with zone" in e for e in res_inv.validation_errors)


def test_data_api_import_and_read_endpoints(db_session: Session) -> None:
    """Verify Stage 2 FastAPI endpoints import synthetic data and serve operational entities."""
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        imp = client.post("/api/v1/data/import/synthetic")
        assert imp.status_code == 200
        assert imp.json()["status"] == "SUCCESS"

        summary = client.get("/api/v1/data/summary")
        assert summary.status_code == 200
        s_json = summary.json()
        assert s_json["products"] == 12
        assert s_json["raw_materials"] == 18
        assert s_json["customer_orders"] == 36

        prods = client.get("/api/v1/data/products")
        assert prods.status_code == 200
        assert len(prods.json()) == 12

        orders = client.get("/api/v1/data/orders")
        assert orders.status_code == 200
        assert len(orders.json()) == 36
    finally:
        app.dependency_overrides.clear()


def test_synthetic_generator_is_reproducible(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    counts_first = generate_all(first)
    counts_second = generate_all(second)
    assert counts_first == counts_second
    for name in ("supplier_product_offers.csv", "supplier_delivery_history.csv", "inventory_batches.csv"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
