"""Pydantic schemas for Stage 2 operational datasets and CSV import results."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    category: str
    unit: str
    storage_condition: str
    volume_per_unit: float
    shelf_life_days: int
    holding_cost_per_unit: float
    waste_cost_per_unit: float
    selling_price: float
    is_simulated: bool
    data_source: str


class RawMaterialRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    material_type: str
    unit: str
    storage_condition: str
    volume_per_unit: float
    shelf_life_days: int
    holding_cost_per_unit: float
    waste_cost_per_unit: float
    standard_cost: float
    is_simulated: bool
    data_source: str


class SupplierRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    region: str
    reliability_score: float
    on_time_rate: float
    payment_terms_days: int
    is_active: bool
    is_simulated: bool
    data_source: str


class ProductionLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    line_type: str
    regular_hours_per_day: float
    max_overtime_hours_per_day: float
    overtime_cost_per_hour: float
    is_active: bool
    is_simulated: bool
    data_source: str


class WarehouseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    location: str
    transport_cost_per_unit: float
    is_simulated: bool
    data_source: str


class CustomerOrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_code: str
    customer_name: str
    product_id: int
    quantity: float
    order_date: date
    due_period_index: int
    priority: str
    backorder_penalty_per_unit: float
    allow_partial: bool
    status: str
    is_simulated: bool
    data_source: str


class InventoryBatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_code: str
    item_type: str
    product_id: int | None
    raw_material_id: int | None
    warehouse_id: int
    storage_zone_id: int
    quantity: float
    unit: str
    received_date: date
    production_date: date | None
    initial_quantity: float | None
    reserved_quantity: float
    expiration_date: date
    days_until_expiry: int
    storage_condition: str
    status: str
    is_simulated: bool
    data_source: str


class SupplierProductOfferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    supplier_id: int
    product_id: int
    unit_purchase_price: float
    lead_time_days: int
    minimum_order_quantity: float
    maximum_available_quantity: float
    order_multiple: float
    active: bool
    is_simulated: bool
    data_source: str


class SupplierDeliveryHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    delivery_code: str
    supplier_id: int
    product_id: int | None
    raw_material_id: int | None
    ordered_quantity: float
    confirmed_quantity: float
    ordered_date: date
    expected_delivery_date: date
    actual_delivery_date: date | None
    delivery_status: str
    delay_days: int
    is_simulated: bool
    data_source: str


class DatasetSummaryResponse(BaseModel):
    simulated_mode: bool
    products: int
    raw_materials: int
    bom_items: int
    suppliers: int
    supplier_materials: int
    production_lines: int
    line_capabilities: int
    warehouses: int
    storage_zones: int
    planning_periods: int
    inventory_batches: int
    customer_orders: int
    purchase_orders: int
    demand_history: int


class ImportDatasetResult(BaseModel):
    dataset_name: str
    filename: str
    row_count: int
    status: Literal["IMPORTED", "FAILED"]
    checksum: str
    validation_errors: list[str] = Field(default_factory=list)


class BulkImportResponse(BaseModel):
    status: Literal["SUCCESS", "PARTIAL_OR_FAILED"]
    is_simulated: bool
    results: list[ImportDatasetResult]


class ImportLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    dataset_name: str
    filename: str
    row_count: int
    status: str
    checksum: str
    validation_errors: list[str]
    is_simulated: bool
    created_at: datetime
