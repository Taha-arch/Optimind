# MVP Pharmaceutical Distribution Data Model

The MVP reuses the existing SQLAlchemy operational schema and adds the minimum entities needed for finished-product replenishment decisions.

## Core entities

- **Product**: finished pharmaceutical product, shelf life, storage condition, unit cost metadata.
- **Warehouse / StorageZone**: distribution location and compatible storage capacity.
- **InventoryBatch**: lot-level quantity, received and production dates, expiry date, quality status, initial quantity, and reserved quantity.
- **CustomerOrder**: open customer demand, due period, priority, and backorder behavior.
- **Supplier**: supplier profile and existing on-time indicator.
- **SupplierProductOffer**: direct supplier/product procurement constraints, including price, lead time, MOQ, availability, and order multiple.
- **SupplierDeliveryHistory**: ordered and confirmed quantities, agreed and actual delivery dates, status, and delay.
- **PurchaseOrder**: existing inbound delivery, including confirmed quantity.
- **DemandHistory**: comparable historical daily demand.

## Validation invariants

- Every lot references a product or raw material, warehouse, and compatible storage zone.
- Available quantity is never negative; reserved quantity cannot exceed the lot quantity.
- Expiration dates must not precede receipt dates.
- Product and warehouse storage conditions must match.
- Supplier offers require positive multiples and availability not below MOQ.
- Delivery confirmations cannot exceed ordered quantities.
- Quarantined lots are excluded from availability and optimization allocation.
