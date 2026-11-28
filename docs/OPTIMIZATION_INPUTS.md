# Optimization Inputs

The existing Pyomo/HiGHS model remains the mathematical engine. `build_problem_from_db()` maps persisted operational records into typed Pydantic inputs.

## Current input coverage

- Finished-product and raw-material inventory batches.
- Batch quantity, status, warehouse, storage condition, and expiry horizon.
- Customer product demand, quantity, due period, priority, and partial-fulfillment behavior.
- Supplier contracts, prices, lead times, MOQ, and availability.
- Confirmed and unconfirmed inbound raw-material purchase quantities.
- Production lines, capabilities, BOM items, warehouse zones, and purchasing budget.
- 14-day planning horizon.

## FEFO and quality behavior

Available finished-goods batches enter expiry-specific variables. The MILP may consume only `AVAILABLE` batches and conserves lot quantities. Waste cost is applied to expired lots. Quarantined batches are excluded before model construction.

## Not yet modelled for direct finished-product supplier offers

The distribution dataset now exposes supplier/product offers, but the current solver purchases raw materials and schedules production. Direct finished-product procurement is not yet a solver decision variable. The existing engine must not claim direct purchase execution for this entity until that formulation is added.

The API does not return HTTP 200 as proof of success. Solver status and independent solution validation determine whether a plan is usable.
