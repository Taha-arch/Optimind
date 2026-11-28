# Proactive Operational Monitoring

KPH OptiMind evaluates deterministic rules over persisted operational records.
Every alert stores its rule ID, severity, explanation, numeric evidence,
affected-record references, recommended review action, first/last detection
timestamps, and lifecycle history. A monitoring alert is advisory: it never
creates a purchase order, changes inventory, schedules production, or executes
an optimization plan.

## Rule definitions

Default limits are configurable through `.env`. Dates and scan timestamps use
UTC. Plan-dependent rules use the latest optimization run only while it is no
older than `MONITORING_PLAN_MAX_AGE_HOURS` (default 24 hours); stale runs are
not treated as current evidence.

| Rule ID | Detection condition and evidence | Severity | Recommended action |
|---|---|---|---|
| `RAW_MATERIAL_BELOW_REORDER_POINT` | For each material with demand history, BOM usage, and an active supplier, compute mean daily material consumption from the last 30 calendar days of recorded demand. The lead-time reorder point is that consumption multiplied by the longest active supplier lead time. Compare it with available, unexpired raw-material batches. Evidence includes on-hand quantity, calculated threshold, daily usage, lead time, supplier, and days of cover. Materials lacking history or a supplier lead time are not evaluated. | Critical when stock is zero or coverage is less than half the selected lead time; warning otherwise when stock is below the point. | Review replenishment options and verify the supplier lead time and next material requirement. |
| `SUPPLIER_DELIVERY_AFTER_PRODUCTION` | For the latest fresh, feasible, validated run, expand planned production quantities through BOM usage by material and period. An in-transit/ordered purchase order is flagged only when its mapped arrival date is later than a production date and current stock plus other deliveries arriving by that date leave a positive material shortfall. Evidence contains required/arrival dates and the calculated shortage. A missing planning-period date prevents evaluation. | Critical when the condition is met. | Confirm the delivery with the supplier, assess another supplier, or review production sequencing. |
| `PRODUCTION_CAPACITY_SHORTFALL` | Sum open-order quantities due inside `MONITORING_HORIZON_DAYS`, subtract available finished goods by product, and estimate minimum hours using each product's fastest active line capability. Compare that lower bound with total active regular plus maximum overtime hours across the same horizon. A product with remaining demand and no capable active line is insufficient. Evidence calls out that this is a lower bound, not a feasible schedule. | Critical when the lower bound exceeds capacity or any required product has no active capable line; warning at or above `MONITORING_CAPACITY_WARNING_PCT` when capacity is not exceeded. | Review line availability, demand priorities, and the plan; no schedule is changed automatically. |
| `ORDER_LIKELY_TO_MISS_DEADLINE` | For open orders in the latest fresh, feasible, validated run, a positive persisted `unfulfilled_quantity` is a projected deadline miss. The due date is resolved through the corresponding planning period. Evidence includes ordered, allocated, and unfulfilled quantities, product unit, due date, and run. Unmapped due periods are not evaluated. | Critical for critical-priority orders or orders due within one day; warning otherwise. | Investigate material, capacity, and allocation constraints and review customer priorities. |
| `INVENTORY_APPROACHING_EXPIRY` | An available, unexpired batch whose stored `expiration_date` is within `MONITORING_EXPIRY_WINDOW_DAYS` of the scan date. Days remaining are calculated from the date, rather than trusting a potentially stale stored countdown. | Critical within `MONITORING_EXPIRY_CRITICAL_DAYS`; warning in the rest of the window. | Review FEFO allocation and planned consumption. No inventory is disposed of or moved automatically. |
| `WAREHOUSE_CAPACITY_RISK` | Calculate each storage zone's eligible occupied volume as available, unexpired batch quantity multiplied by the item's `volume_per_unit`. Compare with zone capacity. Zero capacity with stock is treated as exceeded. Evidence includes used/capacity volume, utilization, storage condition, and batch codes. | Critical at or above 100%; warning at or above `MONITORING_WAREHOUSE_WARNING_PCT`. | Review allocations and compatible storage options before receipt or movement. |
| `BUDGET_UTILIZATION_THRESHOLD` | For the latest fresh, feasible, validated run, divide recorded solver procurement spend by that run's purchasing budget. Evidence includes amount, currency, budget, run, and both thresholds. This is planned solver spend, not paid expenditure. | Warning at or above `MONITORING_BUDGET_WARNING_PCT`; critical at or above `MONITORING_BUDGET_CRITICAL_PCT`. | Review purchase quantities and budget assumptions with a planner. No orders are submitted. |
| `OPTIMIZATION_PLAN_INFEASIBLE` | The latest fresh optimization run is `INFEASIBLE`, or reports `OPTIMAL`/`FEASIBLE` while its persisted validation report is invalid. Evidence includes run status, solver reasons, and validation violations. | Critical. | Inspect diagnostics and assumptions, then create a new plan. No operational change is executed. |

### Calculation boundaries

- The reorder point is a transparent, computed lead-time threshold; no missing
  reorder-point field or synthetic policy value is invented. It uses only
  observed demand, BOM quantities, and active supplier terms.
- Capacity monitoring uses a deliberately optimistic minimum-hour lower bound.
  If that lower bound exceeds maximum hours, the demand cannot fit; a value
  below capacity does not prove a schedule is feasible.
- Supplier lateness and order deadline alerts require the latest run to be
  feasible and validated. When no such current plan exists, those two
  plan-dependent rules do not make a prediction.
- Budget monitoring compares the persisted planned procurement spend against
  the budget configured for that run. It does not interpret commitments as
  invoices or paid expenditure.
- Inventory and warehouse rules use the current inventory snapshot. Historical
  stock levels are not reconstructed.
- Every affected-record reference is a stored record ID/code where available.
  The frontend links each record type to its relevant investigation page.

## Persistence and lifecycle

Alerts use these statuses: `OPEN`, `ACKNOWLEDGED`, `INVESTIGATING`,
`RESOLVED`, and `DISMISSED`. Legal transitions are:

```text
OPEN -> ACKNOWLEDGED | INVESTIGATING | RESOLVED | DISMISSED
ACKNOWLEDGED -> INVESTIGATING | RESOLVED | DISMISSED
INVESTIGATING -> RESOLVED | DISMISSED
RESOLVED and DISMISSED are terminal
```

An active fingerprint is unique in the database. A repeated scan updates the
same active alert's evidence, last-detected time, and occurrence count rather
than inserting a duplicate. If a condition is no longer detected, the alert
stays in its review status and is marked `condition_active=false`, with a
`CONDITION_CLEARED` event. If the condition returns while the alert is still
active, the same alert is reactivated and a `CONDITION_REDETECTED` event is
recorded. Resolving or dismissing an alert does not erase its evidence or event
history; a still-present condition can create a new active alert on a later
scan.

The application records lifecycle action source labels (`manual-api` and
`monitoring-worker`), but the local demo does not authenticate individual
operators. This is audit history, not identity or access control.

## Execution and API

When `MONITORING_ENABLED=true` (default), FastAPI starts one in-process worker.
It scans immediately at startup and repeats every
`MONITORING_INTERVAL_SECONDS` (default 300 seconds). This intentionally simple
worker assumes one backend process. For multi-replica deployment, schedule
exactly one backend worker or add distributed coordination before scaling it.
Redis is not used as a queue or lock.

- `GET /api/v1/monitoring/status` — scheduled worker configuration.
- `GET /api/v1/monitoring/summary` — active/status/severity counts.
- `GET /api/v1/monitoring/alerts` — filtered and paginated alert list.
- `GET /api/v1/monitoring/alerts/{id}` — alert evidence and lifecycle events.
- `POST /api/v1/monitoring/run` — immediately run a scan.
- `PATCH /api/v1/monitoring/alerts/{id}/status` — change alert status with an
  optional note.

The monitoring endpoints have no operator authentication in this local demo.
Do not expose them directly to an untrusted network.

## Verification

`backend/tests/unit/test_monitoring_rules.py` independently exercises each of
the eight detection rules, including warning/critical boundaries.
`backend/tests/integration/test_monitoring_api.py` verifies database-backed
scanning, duplicate prevention, filtered reads, lifecycle transitions, and
event persistence. `backend/tests/unit/test_monitoring_worker.py` verifies
that the scheduled worker runs on startup and can be cancelled cleanly.
