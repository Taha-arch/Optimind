# Synthetic Pharmaceutical Dataset

The bundled dataset is deterministic demonstration data. Generation uses `random.Random(42)` and fixed dates.

Generate or regenerate it with:

```powershell
Set-Location C:\Users\asusr\Projects\Optimind\backend
python scripts\generate_synthetic_data.py
```

The seed contains 12 finished products, 30 lot records, 36 customer order lines, 6 suppliers, 24 supplier/product offers, 60 supplier deliveries, and a 14-day planning horizon.

Included situations:

1. **Surplus and expiry risk**: normal finished-goods lots are mixed with near-expiry stock.
2. **Supply shortage**: some product demand exceeds immediately available quality-released inventory.
3. **Supplier trade-offs**: selected products have multiple offers with different prices, lead times, MOQ, and availability.

All records are marked as simulated with `data_source=synthetic_v1`. No real Dislog, DMD, supplier, customer, or product data is used.
