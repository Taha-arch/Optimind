"""Master data SQLAlchemy models for products, materials, BOM, suppliers, lines, and warehouses."""

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_condition: Mapped[str] = mapped_column(String(16), nullable=False)  # AMBIENT | COLD
    volume_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    shelf_life_days: Mapped[int] = mapped_column(Integer, nullable=False)
    holding_cost_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    waste_cost_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    selling_price: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    bom_items: Mapped[list["BOMItem"]] = relationship(back_populates="product", cascade="all, delete-orphan")
    line_capabilities: Mapped[list["LineCapability"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )


class RawMaterial(Base):
    __tablename__ = "raw_materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    material_type: Mapped[str] = mapped_column(String(32), nullable=False)  # API | EXCIPIENT | PACKAGING
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_condition: Mapped[str] = mapped_column(String(16), nullable=False)  # AMBIENT | COLD
    volume_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    shelf_life_days: Mapped[int] = mapped_column(Integer, nullable=False)
    holding_cost_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    waste_cost_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    standard_cost: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    bom_items: Mapped[list["BOMItem"]] = relationship(back_populates="raw_material")
    supplier_materials: Mapped[list["SupplierMaterial"]] = relationship(back_populates="raw_material")


class BOMItem(Base):
    __tablename__ = "bom_items"
    __table_args__ = (UniqueConstraint("product_id", "raw_material_id", name="uq_bom_product_material"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    raw_material_id: Mapped[int] = mapped_column(ForeignKey("raw_materials.id", ondelete="CASCADE"), nullable=False)
    quantity_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    product: Mapped["Product"] = relationship(back_populates="bom_items")
    raw_material: Mapped["RawMaterial"] = relationship(back_populates="bom_items")


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    reliability_score: Mapped[float] = mapped_column(Float, nullable=False)
    on_time_rate: Mapped[float] = mapped_column(Float, nullable=False)
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    materials: Mapped[list["SupplierMaterial"]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan"
    )


class SupplierMaterial(Base):
    __tablename__ = "supplier_materials"
    __table_args__ = (UniqueConstraint("supplier_id", "raw_material_id", name="uq_supplier_material"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False)
    raw_material_id: Mapped[int] = mapped_column(ForeignKey("raw_materials.id", ondelete="CASCADE"), nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)
    moq: Mapped[float] = mapped_column(Float, nullable=False)
    max_daily_capacity: Mapped[float] = mapped_column(Float, nullable=False)
    is_preferred: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    supplier: Mapped["Supplier"] = relationship(back_populates="materials")
    raw_material: Mapped["RawMaterial"] = relationship(back_populates="supplier_materials")


class SupplierProductOffer(Base):
    __tablename__ = "supplier_product_offers"
    __table_args__ = (UniqueConstraint("supplier_id", "product_id", name="uq_supplier_product_offer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    unit_purchase_price: Mapped[float] = mapped_column(Float, nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)
    minimum_order_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    maximum_available_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    order_multiple: Mapped[float] = mapped_column(Float, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    supplier: Mapped["Supplier"] = relationship()
    product: Mapped["Product"] = relationship()


class ProductionLine(Base):
    __tablename__ = "production_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    line_type: Mapped[str] = mapped_column(String(64), nullable=False)
    regular_hours_per_day: Mapped[float] = mapped_column(Float, nullable=False)
    max_overtime_hours_per_day: Mapped[float] = mapped_column(Float, nullable=False)
    overtime_cost_per_hour: Mapped[float] = mapped_column(Float, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    capabilities: Mapped[list["LineCapability"]] = relationship(
        back_populates="line", cascade="all, delete-orphan"
    )


class LineCapability(Base):
    __tablename__ = "line_capabilities"
    __table_args__ = (UniqueConstraint("line_id", "product_id", name="uq_line_product"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("production_lines.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    production_rate_per_hour: Mapped[float] = mapped_column(Float, nullable=False)
    production_cost_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    setup_cost: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    line: Mapped["ProductionLine"] = relationship(back_populates="capabilities")
    product: Mapped["Product"] = relationship(back_populates="line_capabilities")


class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    location: Mapped[str] = mapped_column(String(100), nullable=False)
    transport_cost_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    storage_zones: Mapped[list["StorageZone"]] = relationship(
        back_populates="warehouse", cascade="all, delete-orphan"
    )


class StorageZone(Base):
    __tablename__ = "storage_zones"
    __table_args__ = (UniqueConstraint("warehouse_id", "code", name="uq_warehouse_zone_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_condition: Mapped[str] = mapped_column(String(16), nullable=False)  # AMBIENT | COLD
    capacity_volume: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_source: Mapped[str] = mapped_column(String(100), default="synthetic_v1", nullable=False)

    warehouse: Mapped["Warehouse"] = relationship(back_populates="storage_zones")
