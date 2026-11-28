"""Deterministic generator for synthetic KPH OptiMind pharmaceutical datasets.

All generated records are explicitly marked is_simulated=True and data_source='synthetic_v1'.
"""

from __future__ import annotations

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

BASE_DATE = date(2026, 12, 1)
DATA_SOURCE = "synthetic_v1"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_all(output_dir: Path) -> dict[str, int]:
    rng = random.Random(42)

    # 1. Products (12 products: 8 AMBIENT, 4 COLD)
    products = [
        ("PROD-001", "AmoxiCore 500mg Tablets", "Antibiotics", "box", "AMBIENT", 0.08, 365, 0.35, 18.0, 24.5),
        ("PROD-002", "CardioStat 20mg Tablets", "Cardiovascular", "box", "AMBIENT", 0.06, 540, 0.30, 22.0, 31.0),
        ("PROD-003", "PainEase 400mg Capsules", "Analgesics", "box", "AMBIENT", 0.07, 365, 0.22, 11.0, 15.5),
        ("PROD-004", "GlucoBalance 850mg Tablets", "Metabolic", "box", "AMBIENT", 0.08, 450, 0.25, 14.0, 19.0),
        ("PROD-005", "NeuroCalm 50mg Capsules", "CNS", "box", "AMBIENT", 0.06, 365, 0.32, 20.0, 29.0),
        ("PROD-006", "RespiraClear Inhaler 200d", "Respiratory", "unit", "AMBIENT", 0.12, 270, 0.45, 28.0, 42.0),
        ("PROD-007", "GastroShield 40mg Capsules", "Gastrointestinal", "box", "AMBIENT", 0.07, 365, 0.28, 16.0, 22.0),
        ("PROD-008", "DermRelief Cream 50g", "Dermatology", "tube", "AMBIENT", 0.09, 240, 0.24, 12.0, 17.5),
        ("PROD-009", "ImmunoVax Bio-Vial 10mL", "Biologics", "vial", "COLD", 0.05, 60, 1.40, 85.0, 125.0),
        ("PROD-010", "InsulGuard Pen 3mL", "Biologics", "pen", "COLD", 0.04, 90, 1.15, 68.0, 96.0),
        ("PROD-011", "OncoMab Infusion 100mg", "Oncology", "vial", "COLD", 0.06, 45, 2.20, 160.0, 240.0),
        ("PROD-012", "HepariSafe Prefilled 0.5mL", "Anticoagulant", "syringe", "COLD", 0.04, 75, 0.95, 52.0, 74.0),
    ]
    product_rows = [
        {
            "code": c, "name": n, "category": cat, "unit": u, "storage_condition": cond,
            "volume_per_unit": vol, "shelf_life_days": sl, "holding_cost_per_unit": hc,
            "waste_cost_per_unit": wc, "selling_price": sp, "is_simulated": True, "data_source": DATA_SOURCE,
        }
        for c, n, cat, u, cond, vol, sl, hc, wc, sp in products
    ]
    write_csv(output_dir / "products.csv", list(product_rows[0].keys()), product_rows)

    # 2. Raw Materials (18 materials: APIs, Excipients, Packaging)
    materials = [
        ("MAT-001", "Amoxicillin Trihydrate API", "API", "kg", "AMBIENT", 0.04, 365, 0.40, 45.0, 48.0),
        ("MAT-002", "Atorvastatin Calcium API", "API", "kg", "AMBIENT", 0.04, 365, 0.55, 62.0, 65.0),
        ("MAT-003", "Ibuprofen Micronized API", "API", "kg", "AMBIENT", 0.05, 365, 0.25, 24.0, 26.0),
        ("MAT-004", "Metformin HCl API", "API", "kg", "AMBIENT", 0.05, 365, 0.22, 20.0, 22.0),
        ("MAT-005", "Pregabalin API", "API", "kg", "AMBIENT", 0.04, 365, 0.50, 58.0, 60.0),
        ("MAT-006", "Salbutamol Aerosol API", "API", "kg", "AMBIENT", 0.04, 270, 0.60, 70.0, 72.0),
        ("MAT-007", "Omeprazole Pellets API", "API", "kg", "AMBIENT", 0.04, 300, 0.42, 46.0, 48.0),
        ("MAT-008", "Hydrocortisone Base API", "API", "kg", "AMBIENT", 0.04, 300, 0.35, 38.0, 40.0),
        ("MAT-009", "Recombinant Antigen Bulk", "API", "L", "COLD", 0.08, 30, 2.50, 240.0, 260.0),
        ("MAT-010", "Insulin Glargine Bulk", "API", "L", "COLD", 0.07, 45, 2.10, 200.0, 215.0),
        ("MAT-011", "Monoclonal Antibody Bulk", "API", "L", "COLD", 0.08, 25, 3.20, 380.0, 410.0),
        ("MAT-012", "Enoxaparin Sodium Bulk", "API", "L", "COLD", 0.06, 40, 1.80, 150.0, 165.0),
        ("MAT-013", "Microcrystalline Cellulose", "EXCIPIENT", "kg", "AMBIENT", 0.06, 730, 0.08, 5.0, 6.0),
        ("MAT-014", "Gelatin Empty Capsules", "EXCIPIENT", "unit", "AMBIENT", 0.02, 730, 0.03, 2.0, 0.8),
        ("MAT-015", "PVC/Alu Blister Foil", "PACKAGING", "unit", "AMBIENT", 0.02, 730, 0.04, 2.5, 1.1),
        ("MAT-016", "Sterile Type-I Glass Vials", "PACKAGING", "unit", "AMBIENT", 0.03, 900, 0.06, 4.0, 1.8),
        ("MAT-017", "Cold-Chain Stabilizer Buffer", "EXCIPIENT", "L", "COLD", 0.05, 60, 0.70, 35.0, 32.0),
        ("MAT-018", "Printed Folding Cartons", "PACKAGING", "unit", "AMBIENT", 0.02, 900, 0.02, 1.2, 0.5),
    ]
    material_rows = [
        {
            "code": c, "name": n, "material_type": t, "unit": u, "storage_condition": cond,
            "volume_per_unit": vol, "shelf_life_days": sl, "holding_cost_per_unit": hc,
            "waste_cost_per_unit": wc, "standard_cost": sc, "is_simulated": True, "data_source": DATA_SOURCE,
        }
        for c, n, t, u, cond, vol, sl, hc, wc, sc in materials
    ]
    mat_units = {m[0]: m[3] for m in materials}
    write_csv(output_dir / "raw_materials.csv", list(material_rows[0].keys()), material_rows)

    # 3. BOM Items
    bom_specs = [
        ("PROD-001", [("MAT-001", 0.05), ("MAT-013", 0.04), ("MAT-015", 1.0), ("MAT-018", 1.0)]),
        ("PROD-002", [("MAT-002", 0.03), ("MAT-013", 0.04), ("MAT-015", 1.0), ("MAT-018", 1.0)]),
        ("PROD-003", [("MAT-003", 0.06), ("MAT-014", 1.0), ("MAT-015", 1.0), ("MAT-018", 1.0)]),
        ("PROD-004", [("MAT-004", 0.08), ("MAT-013", 0.05), ("MAT-015", 1.0), ("MAT-018", 1.0)]),
        ("PROD-005", [("MAT-005", 0.03), ("MAT-014", 1.0), ("MAT-015", 1.0), ("MAT-018", 1.0)]),
        ("PROD-006", [("MAT-006", 0.02), ("MAT-013", 0.02), ("MAT-018", 1.0)]),
        ("PROD-007", [("MAT-007", 0.04), ("MAT-014", 1.0), ("MAT-015", 1.0), ("MAT-018", 1.0)]),
        ("PROD-008", [("MAT-008", 0.03), ("MAT-013", 0.05), ("MAT-018", 1.0)]),
        ("PROD-009", [("MAT-009", 0.02), ("MAT-017", 0.03), ("MAT-016", 1.0), ("MAT-018", 1.0)]),
        ("PROD-010", [("MAT-010", 0.015), ("MAT-017", 0.02), ("MAT-016", 1.0), ("MAT-018", 1.0)]),
        ("PROD-011", [("MAT-011", 0.025), ("MAT-017", 0.03), ("MAT-016", 1.0), ("MAT-018", 1.0)]),
        ("PROD-012", [("MAT-012", 0.015), ("MAT-017", 0.02), ("MAT-016", 1.0), ("MAT-018", 1.0)]),
    ]
    bom_rows = []
    for pcode, items in bom_specs:
        for mcode, qty in items:
            bom_rows.append({
                "product_code": pcode,
                "raw_material_code": mcode,
                "quantity_per_unit": qty,
                "unit": mat_units[mcode],
                "is_simulated": True,
                "data_source": DATA_SOURCE,
            })
    write_csv(output_dir / "bom_items.csv", list(bom_rows[0].keys()), bom_rows)

    # 4. Suppliers (6 suppliers; SUP-001 is Supplier A for demonstration scenario)
    suppliers = [
        ("SUP-001", "Supplier A - AlphaChem Pharma APIs", "EU-Central", 0.96, 0.95, 30, True),
        ("SUP-002", "Supplier B - BioVector Cold Biologics", "EU-North", 0.94, 0.92, 45, True),
        ("SUP-003", "Supplier C - MedPack Sterile Containers", "Domestic", 0.98, 0.97, 30, True),
        ("SUP-004", "Supplier D - SyntheCore Excipients", "Asia-Pacific", 0.89, 0.87, 60, True),
        ("SUP-005", "Supplier E - RapidBackup APIs", "EU-West", 0.91, 0.90, 15, True),
        ("SUP-006", "Supplier F - CryoPure Reagents", "North America", 0.93, 0.91, 30, True),
    ]
    supplier_rows = [
        {
            "code": c, "name": n, "region": r, "reliability_score": rel,
            "on_time_rate": otr, "payment_terms_days": pt, "is_active": act,
            "is_simulated": True, "data_source": DATA_SOURCE,
        }
        for c, n, r, rel, otr, pt, act in suppliers
    ]
    write_csv(output_dir / "suppliers.csv", list(supplier_rows[0].keys()), supplier_rows)

    # 5. Supplier Materials (Every material has 2 suppliers: primary + backup with realistic lead times & prices)
    sup_mat_rows = []
    primary_map = {
        "MAT-001": ("SUP-001", 46.0, 1, 20.0, 300.0),
        "MAT-002": ("SUP-001", 63.0, 1, 15.0, 250.0),
        "MAT-003": ("SUP-001", 25.0, 1, 25.0, 350.0),
        "MAT-004": ("SUP-004", 21.0, 2, 30.0, 400.0),
        "MAT-005": ("SUP-001", 58.0, 1, 15.0, 250.0),
        "MAT-006": ("SUP-005", 71.0, 1, 10.0, 200.0),
        "MAT-007": ("SUP-001", 46.0, 1, 20.0, 250.0),
        "MAT-008": ("SUP-004", 39.0, 2, 20.0, 250.0),
        "MAT-009": ("SUP-002", 255.0, 1, 5.0, 120.0),
        "MAT-010": ("SUP-002", 210.0, 1, 5.0, 120.0),
        "MAT-011": ("SUP-006", 395.0, 2, 4.0, 100.0),
        "MAT-012": ("SUP-002", 160.0, 1, 5.0, 120.0),
        "MAT-013": ("SUP-004", 5.8, 1, 50.0, 800.0),
        "MAT-014": ("SUP-003", 0.75, 1, 200.0, 3000.0),
        "MAT-015": ("SUP-003", 1.05, 1, 300.0, 5000.0),
        "MAT-016": ("SUP-003", 1.70, 1, 200.0, 3000.0),
        "MAT-017": ("SUP-006", 31.0, 1, 10.0, 200.0),
        "MAT-018": ("SUP-003", 0.48, 1, 400.0, 6000.0),
    }
    backup_map = {
        "MAT-001": ("SUP-005", 54.0, 0, 10.0, 250.0),
        "MAT-002": ("SUP-005", 73.0, 0, 10.0, 200.0),
        "MAT-003": ("SUP-005", 30.0, 0, 15.0, 250.0),
        "MAT-004": ("SUP-001", 24.5, 1, 20.0, 300.0),
        "MAT-005": ("SUP-005", 68.0, 0, 10.0, 200.0),
        "MAT-006": ("SUP-001", 76.0, 2, 10.0, 150.0),
        "MAT-007": ("SUP-005", 53.0, 0, 15.0, 200.0),
        "MAT-008": ("SUP-005", 45.0, 1, 15.0, 200.0),
        "MAT-009": ("SUP-006", 290.0, 1, 4.0, 100.0),
        "MAT-010": ("SUP-006", 240.0, 1, 4.0, 100.0),
        "MAT-011": ("SUP-002", 435.0, 1, 3.0, 80.0),
        "MAT-012": ("SUP-006", 185.0, 1, 4.0, 100.0),
        "MAT-013": ("SUP-003", 6.9, 0, 25.0, 500.0),
        "MAT-014": ("SUP-004", 0.90, 2, 200.0, 2500.0),
        "MAT-015": ("SUP-004", 1.25, 2, 300.0, 4000.0),
        "MAT-016": ("SUP-006", 2.05, 1, 150.0, 2500.0),
        "MAT-017": ("SUP-002", 36.0, 1, 10.0, 180.0),
        "MAT-018": ("SUP-004", 0.60, 2, 400.0, 5000.0),
    }
    for mcode, (sup, price, lt, moq, cap) in primary_map.items():
        sup_mat_rows.append({
            "supplier_code": sup, "raw_material_code": mcode, "unit_price": price,
            "lead_time_days": lt, "moq": moq, "max_daily_capacity": cap,
            "is_preferred": True, "is_simulated": True, "data_source": DATA_SOURCE,
        })
    for mcode, (sup, price, lt, moq, cap) in backup_map.items():
        sup_mat_rows.append({
            "supplier_code": sup, "raw_material_code": mcode, "unit_price": price,
            "lead_time_days": lt, "moq": moq, "max_daily_capacity": cap,
            "is_preferred": False, "is_simulated": True, "data_source": DATA_SOURCE,
        })
    write_csv(output_dir / "supplier_materials.csv", list(sup_mat_rows[0].keys()), sup_mat_rows)

    # 6. Production Lines (4 lines)
    lines = [
        ("LINE-01", "High-Speed Tablet Press A", "SOLID_TABLET", 16.0, 4.0, 140.0, True),
        ("LINE-02", "Encapsulation & Blister Line B", "CAPSULE_SOLID", 16.0, 4.0, 130.0, True),
        ("LINE-03", "Topical & Inhalation Line C", "SEMISOLID_DEVICE", 14.0, 3.0, 120.0, True),
        ("LINE-04", "Aseptic Cold-Fill Biologics Line D", "STERILE_COLD", 16.0, 4.0, 210.0, True),
    ]
    line_rows = [
        {
            "code": c, "name": n, "line_type": lt, "regular_hours_per_day": reg,
            "max_overtime_hours_per_day": ot, "overtime_cost_per_hour": otc,
            "is_active": act, "is_simulated": True, "data_source": DATA_SOURCE,
        }
        for c, n, lt, reg, ot, otc, act in lines
    ]
    write_csv(output_dir / "production_lines.csv", list(line_rows[0].keys()), line_rows)

    # 7. Line Capabilities
    capabilities = [
        ("LINE-01", "PROD-001", 120.0, 4.2, 260.0),
        ("LINE-01", "PROD-002", 140.0, 4.8, 280.0),
        ("LINE-01", "PROD-004", 130.0, 3.6, 240.0),
        ("LINE-02", "PROD-001", 95.0, 4.8, 300.0),
        ("LINE-02", "PROD-003", 130.0, 3.1, 210.0),
        ("LINE-02", "PROD-005", 110.0, 4.5, 250.0),
        ("LINE-02", "PROD-007", 115.0, 3.9, 230.0),
        ("LINE-03", "PROD-006", 80.0, 6.2, 320.0),
        ("LINE-03", "PROD-008", 110.0, 3.4, 200.0),
        ("LINE-03", "PROD-003", 90.0, 3.8, 240.0),
        ("LINE-04", "PROD-009", 65.0, 16.5, 520.0),
        ("LINE-04", "PROD-010", 85.0, 12.0, 450.0),
        ("LINE-04", "PROD-011", 50.0, 28.0, 650.0),
        ("LINE-04", "PROD-012", 90.0, 10.5, 420.0),
    ]
    cap_rows = [
        {
            "line_code": lc, "product_code": pc, "production_rate_per_hour": rate,
            "production_cost_per_unit": pcost, "setup_cost": scost,
            "is_simulated": True, "data_source": DATA_SOURCE,
        }
        for lc, pc, rate, pcost, scost in capabilities
    ]
    write_csv(output_dir / "line_capabilities.csv", list(cap_rows[0].keys()), cap_rows)

    # 8. Warehouses (3 warehouses) & Storage Zones (5 zones)
    warehouses = [
        ("WH-01", "Central GMP Distribution Hub", "Zurich-North", 0.45),
        ("WH-02", "Regional Pharma Fulfillment Center", "Basel-East", 0.60),
        ("WH-03", "Cold-Chain Biologics Vault", "Geneva-BioPark", 0.85),
    ]
    wh_rows = [
        {
            "code": c, "name": n, "location": loc, "transport_cost_per_unit": tc,
            "is_simulated": True, "data_source": DATA_SOURCE,
        }
        for c, n, loc, tc in warehouses
    ]
    write_csv(output_dir / "warehouses.csv", list(wh_rows[0].keys()), wh_rows)

    zones = [
        ("WH-01", "WH01-AMB", "AMBIENT", 1200.0),
        ("WH-01", "WH01-CLD", "COLD", 320.0),
        ("WH-02", "WH02-AMB", "AMBIENT", 900.0),
        ("WH-02", "WH02-CLD", "COLD", 200.0),
        ("WH-03", "WH03-CLD", "COLD", 500.0),
    ]
    zone_rows = [
        {
            "warehouse_code": wc, "code": zc, "storage_condition": cond,
            "capacity_volume": cap, "is_simulated": True, "data_source": DATA_SOURCE,
        }
        for wc, zc, cond, cap in zones
    ]
    write_csv(output_dir / "storage_zones.csv", list(zone_rows[0].keys()), zone_rows)

    # 9. Planning Periods (14 days) & Company Budget
    period_rows = [
        {
            "period_index": t,
            "period_date": (BASE_DATE + timedelta(days=t)).isoformat(),
            "label": f"Day {t + 1}",
            "is_simulated": True,
            "data_source": DATA_SOURCE,
        }
        for t in range(14)
    ]
    write_csv(output_dir / "planning_periods.csv", list(period_rows[0].keys()), period_rows)

    budget_rows = [
        {
            "code": "DEFAULT-7D",
            "total_purchasing_budget": 145000.0,
            "currency": "USD",
            "horizon_days": 14,
            "is_simulated": True,
            "data_source": DATA_SOURCE,
        }
    ]
    write_csv(output_dir / "company_budgets.csv", list(budget_rows[0].keys()), budget_rows)

    # 10. Initial Inventory Batches (raw materials + finished products)
    inv_rows = []
    # Raw materials in WH-01 (ambient) or WH-03 (cold)
    mat_init_qty = {
        "MAT-001": 60.0, "MAT-002": 45.0, "MAT-003": 80.0, "MAT-004": 95.0,
        "MAT-005": 40.0, "MAT-006": 25.0, "MAT-007": 45.0, "MAT-008": 50.0,
        "MAT-009": 18.0, "MAT-010": 16.0, "MAT-011": 14.0, "MAT-012": 18.0,
        "MAT-013": 180.0, "MAT-014": 1800.0, "MAT-015": 2800.0, "MAT-016": 1200.0,
        "MAT-017": 35.0, "MAT-018": 3200.0,
    }
    for idx, (mcode, _n, _t, unit, cond, *_rest) in enumerate(materials, start=1):
        wh_code = "WH-01" if cond == "AMBIENT" else "WH-03"
        z_code = "WH01-AMB" if cond == "AMBIENT" else "WH03-CLD"
        days_exp = 3 if mcode == "MAT-011" else (5 if mcode == "MAT-009" else 120)
        inv_rows.append({
            "batch_code": f"LOT-RM-{idx:03d}",
            "item_type": "RAW_MATERIAL",
            "product_code": "",
            "raw_material_code": mcode,
            "warehouse_code": wh_code,
            "storage_zone_code": z_code,
            "quantity": mat_init_qty[mcode],
            "unit": unit,
            "received_date": (BASE_DATE - timedelta(days=15)).isoformat(),
            "production_date": (BASE_DATE - timedelta(days=60)).isoformat(),
            "initial_quantity": mat_init_qty[mcode],
            "reserved_quantity": 0.0,
            "expiration_date": (BASE_DATE + timedelta(days=days_exp)).isoformat(),
            "days_until_expiry": days_exp,
            "storage_condition": cond,
            "status": "AVAILABLE",
            "is_simulated": True,
            "data_source": DATA_SOURCE,
        })

    # Finished goods initial stock (moderate buffer, with 1 near-expiry batch)
    prod_init = {
        "PROD-001": 320.0, "PROD-002": 260.0, "PROD-003": 420.0, "PROD-004": 310.0,
        "PROD-005": 180.0, "PROD-006": 140.0, "PROD-007": 210.0, "PROD-008": 190.0,
        "PROD-009": 95.0, "PROD-010": 110.0, "PROD-011": 65.0, "PROD-012": 120.0,
    }
    for idx, (pcode, _n, _cat, unit, cond, *_rest) in enumerate(products, start=1):
        wh_code = "WH-02" if cond == "AMBIENT" else "WH-03"
        z_code = "WH02-AMB" if cond == "AMBIENT" else "WH03-CLD"
        days_exp = 4 if pcode == "PROD-011" else 90
        inv_rows.append({
            "batch_code": f"LOT-FG-{idx:03d}",
            "item_type": "PRODUCT",
            "product_code": pcode,
            "raw_material_code": "",
            "warehouse_code": wh_code,
            "storage_zone_code": z_code,
            "quantity": prod_init[pcode],
            "unit": unit,
            "received_date": (BASE_DATE - timedelta(days=10)).isoformat(),
            "production_date": (BASE_DATE - timedelta(days=30)).isoformat(),
            "initial_quantity": prod_init[pcode],
            "reserved_quantity": 20.0 if pcode == "PROD-003" else 0.0,
            "expiration_date": (BASE_DATE + timedelta(days=days_exp)).isoformat(),
            "days_until_expiry": days_exp,
            "storage_condition": cond,
            "status": "QUARANTINED" if pcode == "PROD-012" else "AVAILABLE",
            "is_simulated": True,
            "data_source": DATA_SOURCE,
        })
    write_csv(output_dir / "inventory_batches.csv", list(inv_rows[0].keys()), inv_rows)

    # 11. Customer Orders (36 orders across products & periods 0..6)
    customers = [
        "Helvetia Hospital Network",
        "MedLine Regional Pharmacies",
        "Nordic Care Clinics",
        "AlpenHealth Distributors",
        "CityGeneral Medical Center",
        "BioCare Specialty Pharmacy",
    ]
    priorities = [("CRITICAL", 120.0, False), ("HIGH", 65.0, True), ("STANDARD", 35.0, True)]
    order_rows = []
    for i in range(36):
        pcode = products[i % len(products)][0]
        due_t = 1 + (i % 13)  # periods 1..13 across the 14-day horizon
        prio, penalty, allow_partial = priorities[i % len(priorities)]
        base_qty = 90 if products[i % len(products)][4] == "COLD" else 220
        qty = float(base_qty + (i % 4) * 45)
        order_rows.append({
            "order_code": f"ORD-{i + 1:03d}",
            "customer_name": customers[i % len(customers)],
            "product_code": pcode,
            "quantity": qty,
            "order_date": (BASE_DATE - timedelta(days=2)).isoformat(),
            "due_period_index": due_t,
            "priority": prio,
            "backorder_penalty_per_unit": penalty,
            "allow_partial": allow_partial,
            "status": "OPEN",
            "is_simulated": True,
            "data_source": DATA_SOURCE,
        })
    write_csv(output_dir / "customer_orders.csv", list(order_rows[0].keys()), order_rows)

    # 12. In-Transit Purchase Orders
    po_rows = [
        {
            "po_code": "PO-1001", "supplier_code": "SUP-001", "raw_material_code": "MAT-001",
            "quantity": 120.0, "unit_price": 46.0, "order_period_index": -1,
            "confirmed_quantity": 120.0,
            "expected_arrival_period_index": 1, "status": "IN_TRANSIT",
            "is_simulated": True, "data_source": DATA_SOURCE,
        },
        {
            "po_code": "PO-1002", "supplier_code": "SUP-002", "raw_material_code": "MAT-009",
            "quantity": 20.0, "unit_price": 255.0, "order_period_index": -1,
            "confirmed_quantity": 20.0,
            "expected_arrival_period_index": 1, "status": "IN_TRANSIT",
            "is_simulated": True, "data_source": DATA_SOURCE,
        },
        {
            "po_code": "PO-1003", "supplier_code": "SUP-003", "raw_material_code": "MAT-015",
            "quantity": 1800.0, "unit_price": 1.05, "order_period_index": -1,
            "confirmed_quantity": 1800.0,
            "expected_arrival_period_index": 2, "status": "IN_TRANSIT",
            "is_simulated": True, "data_source": DATA_SOURCE,
        },
        {
            "po_code": "PO-1004", "supplier_code": "SUP-006", "raw_material_code": "MAT-011",
            "quantity": 15.0, "unit_price": 395.0, "order_period_index": -1,
            "confirmed_quantity": 10.0,
            "expected_arrival_period_index": 2, "status": "IN_TRANSIT",
            "is_simulated": True, "data_source": DATA_SOURCE,
        },
    ]
    write_csv(output_dir / "purchase_orders.csv", list(po_rows[0].keys()), po_rows)

    # 13. Supplier product offers (two fictional finished-product offers for selected trade-offs)
    offer_rows = []
    for p_idx, (pcode, _n, _cat, _u, cond, *_rest) in enumerate(products):
        primary = "SUP-001" if p_idx % 2 == 0 else "SUP-002"
        backup = "SUP-005" if p_idx % 2 == 0 else "SUP-006"
        base_price = 18.0 + p_idx * 7.0
        offer_rows.append({
            "supplier_code": primary,
            "product_code": pcode,
            "unit_purchase_price": round(base_price, 2),
            "lead_time_days": 2 + (p_idx % 3),
            "minimum_order_quantity": 100.0,
            "maximum_available_quantity": 800.0,
            "order_multiple": 10.0,
            "active": True,
            "is_simulated": True,
            "data_source": DATA_SOURCE,
        })
        offer_rows.append({
            "supplier_code": backup,
            "product_code": pcode,
            "unit_purchase_price": round(base_price * 1.12, 2),
            "lead_time_days": 1 + (p_idx % 2),
            "minimum_order_quantity": 50.0,
            "maximum_available_quantity": 400.0,
            "order_multiple": 5.0,
            "active": True,
            "is_simulated": True,
            "data_source": DATA_SOURCE,
        })
    write_csv(output_dir / "supplier_product_offers.csv", list(offer_rows[0].keys()), offer_rows)

    # 14. Historical supplier deliveries (deterministic delay and confirmation evidence)
    delivery_rows = []
    delivery_suppliers = ["SUP-001", "SUP-002", "SUP-003", "SUP-004", "SUP-005", "SUP-006"]
    for s_idx, supplier_code in enumerate(delivery_suppliers):
        for d_idx in range(10):
            pcode = products[(s_idx + d_idx) % len(products)][0]
            ordered = 100.0 + d_idx * 25.0
            confirmed = ordered if d_idx not in ({0, 4, 7} if s_idx in (1, 4) else {6}) else ordered * 0.75
            ordered_date = BASE_DATE - timedelta(days=60 + d_idx * 3)
            agreed_lead = 2 + s_idx % 4
            delay = 3 if d_idx in ({2, 5, 8} if s_idx in (1, 3) else set()) else (1 if d_idx == 7 else 0)
            expected = ordered_date + timedelta(days=agreed_lead)
            actual = expected + timedelta(days=delay)
            delivery_rows.append({
                "delivery_code": f"DLV-{s_idx + 1:02d}-{d_idx + 1:02d}",
                "supplier_code": supplier_code,
                "product_code": pcode,
                "raw_material_code": "",
                "ordered_quantity": ordered,
                "confirmed_quantity": round(confirmed, 2),
                "ordered_date": ordered_date.isoformat(),
                "expected_delivery_date": expected.isoformat(),
                "actual_delivery_date": actual.isoformat(),
                "delivery_status": "LATE" if delay > 0 else "DELIVERED",
                "delay_days": delay,
                "is_simulated": True,
                "data_source": DATA_SOURCE,
            })
    write_csv(output_dir / "supplier_delivery_history.csv", list(delivery_rows[0].keys()), delivery_rows)

    # 15. Demand History (30 days x 12 products = 360 rows)
    hist_rows = []
    for p_idx, (pcode, _n, _cat, _u, cond, *_rest) in enumerate(products):
        mean_val = 110.0 if cond == "COLD" else 260.0
        for d in range(30, 0, -1):
            h_date = BASE_DATE - timedelta(days=d)
            seasonal = 1.0 + 0.15 * math.sin((30 - d + p_idx) / 4.0)
            spike = 1.45 if (pcode == "PROD-009" and d in (3, 4)) else 1.0
            demanded = round(max(20.0, mean_val * seasonal * spike + rng.uniform(-20, 25)), 1)
            fulfilled = round(demanded * (0.88 if spike > 1.0 else 0.98), 1)
            hist_rows.append({
                "product_code": pcode,
                "history_date": h_date.isoformat(),
                "quantity_demanded": demanded,
                "quantity_fulfilled": fulfilled,
                "is_simulated": True,
                "data_source": DATA_SOURCE,
            })
    write_csv(output_dir / "demand_history.csv", list(hist_rows[0].keys()), hist_rows)

    return {
        "products": len(product_rows),
        "raw_materials": len(material_rows),
        "bom_items": len(bom_rows),
        "suppliers": len(supplier_rows),
        "supplier_materials": len(sup_mat_rows),
        "production_lines": len(line_rows),
        "line_capabilities": len(cap_rows),
        "warehouses": len(wh_rows),
        "storage_zones": len(zone_rows),
        "planning_periods": len(period_rows),
        "company_budgets": len(budget_rows),
        "inventory_batches": len(inv_rows),
        "customer_orders": len(order_rows),
        "purchase_orders": len(po_rows),
        "supplier_product_offers": len(offer_rows),
        "supplier_delivery_history": len(delivery_rows),
        "demand_history": len(hist_rows),
    }


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[2] / "data" / "synthetic"
    counts = generate_all(target)
    print("Generated synthetic datasets:", counts)
