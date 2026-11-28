"""Operational SQLAlchemy models for periods, inventory, orders, demand history, budget, and import logs."""

from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PlanningPeriod(Base):
    __tablename__ = "planning_periods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    period_index: Mapped[int] = mapped_column(Integer, unique=True, index=True, nullable=False)
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)


class CompanyBudget(Base):
    __tablename__ = "company_budgets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    total_purchasing_budget: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)


class InventoryBatch(Base):
    __tablename__ = "inventory_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    item_type: Mapped[str] = mapped_column(String(16), nullable=False)  # PRODUCT | RAW_MATERIAL
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    raw_material_id: Mapped[int | None] = mapped_column(ForeignKey("raw_materials.id"), nullable=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), nullable=False)
    storage_zone_id: Mapped[int] = mapped_column(ForeignKey("storage_zones.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    received_date: Mapped[date] = mapped_column(Date, nullable=False)
    production_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    initial_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    reserved_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    expiration_date: Mapped[date] = mapped_column(Date, nullable=False)
    days_until_expiry: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_condition: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="AVAILABLE", nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    product = relationship("Product")
    raw_material = relationship("RawMaterial")
    warehouse = relationship("Warehouse")
    storage_zone = relationship("StorageZone")


class CustomerOrder(Base):
    __tablename__ = "customer_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    customer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)  # CRITICAL | HIGH | STANDARD
    backorder_penalty_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    allow_partial: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="OPEN", nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    product = relationship("Product")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    po_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), nullable=False)
    raw_material_id: Mapped[int] = mapped_column(ForeignKey("raw_materials.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    confirmed_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    order_period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_arrival_period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="IN_TRANSIT", nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    supplier = relationship("Supplier")
    raw_material = relationship("RawMaterial")


class DemandHistory(Base):
    __tablename__ = "demand_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    history_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    quantity_demanded: Mapped[float] = mapped_column(Float, nullable=False)
    quantity_fulfilled: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    product = relationship("Product")


class SupplierDeliveryHistory(Base):
    __tablename__ = "supplier_delivery_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    delivery_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    raw_material_id: Mapped[int | None] = mapped_column(ForeignKey("raw_materials.id"), nullable=True)
    ordered_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    confirmed_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    ordered_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(16), nullable=False)
    delay_days: Mapped[int] = mapped_column(Integer, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    supplier = relationship("Supplier")
    product = relationship("Product")
    raw_material = relationship("RawMaterial")


class DataImportLog(Base):
    __tablename__ = "data_import_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_name: Mapped[str] = mapped_column(String(64), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    validation_errors: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
