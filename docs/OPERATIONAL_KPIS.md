# Operational KPI Definitions

This document defines the operational summary returned by
`GET /api/v1/operations/kpis` and the date-filtered demand analysis returned by
`GET /api/v1/operations/demand`. These endpoints aggregate existing models; no
parallel operational models are introduced.

## Filters and provenance

Both endpoints accept:

| Parameter | Meaning |
|---|---|
| `start_date` | Inclusive lower bound (`YYYY-MM-DD`). |
| `end_date` | Inclusive upper bound (`YYYY-MM-DD`). |
| `horizon_days` | Planning horizon from 1 to 30 days; defaults to 7. |

The API rejects a start date later than the end date with HTTP 422. Order
metrics use `CustomerOrder.order_date`; demand metrics use
`DemandHistory.history_date`. Optimization utilization selects a validated run
whose `created_at` falls in the requested date range and whose horizon matches
exactly.

Inventory and warehouse utilization are current snapshots, not historical
balances. The configured purchasing budget is also not date-versioned. Neither
is reconstructed from the date filters. Expiry counts and regular-capacity
hours use the selected planning horizon.

`data_classification` is derived from the `is_simulated` flags of records used
by the response:

- `simulated`: every contributing record is marked simulated.
- `actual`: every contributing record is marked non-simulated.
- `mixed`: both types contribute.
- `no_data`: no contributing records exist.

The legacy `is_simulated` boolean is true only for `simulated`; use
`data_classification` to distinguish actual, mixed, and empty datasets.

## Metric definitions

| KPI | Calculation and scope | Availability and caveats |
|---|---|---|
| Total customer orders | Count of all order records whose `order_date` is in the selected date range. `total_ordered_by_unit` sums their quantities grouped by `Product.unit`. | `total_ordered_units` is populated only when the selected records share one unit; otherwise it is `null`, avoiding an invalid sum across boxes, vials, tubes, and other units. |
| Open orders | Count and per-unit quantity for records with status `OPEN`, within the selected order-date range. | Other statuses still contribute to total customer order count and ordered quantity. |
| Orders at risk | Count of open orders whose full quantity is not covered by available, unexpired finished-goods stock. Stock is allocated within each product by earliest `due_period_index`, then `CRITICAL`, `HIGH`, `STANDARD` priority, then order code. | This is explicitly pre-plan exposure: future production and inbound inventory are excluded. At-risk quantity is provided by unit; its scalar is `null` when units differ. |
| Order fulfillment rate | Not calculated. | Customer orders have no delivered or fulfilled quantity, so an order-level fulfillment rate cannot be derived. |
| Historical demand fulfillment rate | For each product with positive demand, sum `min(quantity_demanded, quantity_fulfilled)` per history row and divide by that product's total demanded quantity. The KPI is the unweighted arithmetic mean of those product percentages. | This is a historical demand measure, not order fulfillment. Per-product capping prevents one row from reporting more than 100% satisfaction. |
| Unfulfilled demand | Per history row, `max(quantity_demanded - quantity_fulfilled, 0)`, grouped by product unit. | The scalar is available only if selected history has one unit. No payment or shipment assumptions are made. |
| Stock coverage | Minimum product-level `available finished-goods quantity / blended daily demand` in days. The daily baseline is the demand service's equal blend of the observed mean and alpha-0.3 exponential moving average. | A scalar is returned only when every returned product has at least three history observations and a usable baseline. The demand page also shows coverage per product. |
| Demand forecast | For each product, the daily baseline is `0.5 × observed mean + 0.5 × EMA(alpha=0.3)`. The seven-day forecast is baseline × 7; the selected-horizon forecast is baseline × `horizon_days`. | Forecasts are per product and retain that product's unit. Aggregate scalar forecasts are returned only for a single common unit. If any product has fewer than three observations in the selected date range, aggregate forecasts are `null`; product forecasts with insufficient history are also unavailable. The 7-day uncertainty band is `max(0, forecast − 1.96 × sample_stddev × sqrt(7))` to `forecast + 1.96 × sample_stddev × sqrt(7)`. |
| Available finished goods / raw materials | Sum eligible `AVAILABLE` batches with `days_until_expiry >= 0`, grouped by the corresponding product or material unit. | Scalar totals are omitted across unlike units. Finished-goods stock excludes expired and non-available batches. |
| Inventory value | Not calculated for total inventory. | Products have selling prices and holding costs, but no manufacturing/book cost. A selling price is not used as inventory cost. |
| Raw-material inventory value | Eligible available raw-material batch quantity × that material's `standard_cost`, summed in the configured budget currency. | This is a partial raw-material valuation, not total inventory value. |
| Materials below reorder threshold | Not calculated. | `RawMaterial` has no reorder-point or threshold field. Supplier MOQ is not treated as a reorder threshold. |
| Raw-material BOM shortfall | For selected open orders, subtract eligible finished goods from each product's ordered quantity, multiply the remaining production need by its BOM quantities, and compare each material need with available material plus in-transit purchase orders arriving within the selected horizon/date window. | Reported separately as a count and material codes; this is a net BOM shortfall, not a reorder-point alert. |
| Expiring batches | Count available, unexpired batches with `days_until_expiry <= horizon_days`. | `days_until_expiry` is relative to the stored inventory snapshot. |
| Regular production capacity | Sum active production-line `regular_hours_per_day × horizon_days`. A separate legacy field reports the seven-day equivalent. | Overtime is excluded from available regular hours. |
| Planned capacity utilization | The `avg_line_utilization_pct` persisted by the latest valid `OPTIMAL` or `FEASIBLE` run for the exact selected horizon and date range. The solver defines this as the arithmetic mean of its line-period utilization percentages. | This is a solver plan metric, not measured production utilization. The response includes the source run code. |
| Production plan completion | Not calculated. | No actual production completion records are modeled. |
| Procurement expenditure | Not calculated. | Purchase orders contain quantity and unit price but no invoice, payment, or realized expenditure records. |
| Purchase-order value | Sum of quantity × unit price for non-cancelled, non-rejected purchase orders. Returned as `purchase_order_commitments`, distinct from expenditure. | Purchase orders have no currency field; values are assumed to use the configured company-budget currency. For date-filtered totals, `order_period_index` must map to a dated `PlanningPeriod`. If any relevant PO is unmapped, the filtered total is `null` and its value is reported as `undated_procurement_value`. |
| Ambient / cold warehouse utilization | Eligible batch volume (`quantity × item volume_per_unit`) divided by total capacity of zones with the corresponding storage condition. | A missing or zero-capacity denominator returns `null`. |

`metric_notes` accompanies KPI responses with the most important limitations
for each unavailable or qualified metric.

## Existing data model and bundled sample

The dashboard reuses the existing models for products, raw materials, BOMs,
suppliers and supplier-material terms, production lines and capabilities,
warehouses and storage zones, customer orders, demand history, inventory
batches, purchase orders, planning periods, company budgets, optimization
runs, and scenarios. No duplicate data model was added.

The bundled CSVs contain 36 customer orders, 12 products, 18 raw materials, 46
BOM rows, 6 suppliers, 36 supplier-material terms, 4 production lines, 3
warehouses, 5 storage zones, 30 inventory batches, 360 daily demand-history
rows, 7 planning periods, 4 purchase orders, and 1 company budget. Product
quantities span six distinct units, which is why cross-unit quantity totals are
not presented as a single number.

The four sample purchase orders are in transit and have
`order_period_index = -1`; the available planning periods are indexed 0–6 and
dated 2026-12-01 through 2026-12-07. Their amounts therefore cannot be assigned
to a date-filtered window without inventing a date. All-time purchase-order
value remains reportable; date-filtered value is explicitly unavailable when
those unmapped records could affect the result.

## Frontend behavior

The Command Center sends the same inclusive date range and planning horizon to
the KPI and demand endpoints. Demand charts and forecasts update with the
filters; optimization and scenario activity is date-filtered by its recorded
creation time. Refresh re-queries the health, KPI, demand, optimization-run,
and scenario data.

The dashboard labels unavailable values rather than substituting zero. It
reports data provenance and keeps paid procurement expenditure distinct from
purchase-order value. Demand charts and quantity breakdowns preserve product
units rather than summing unlike units.
