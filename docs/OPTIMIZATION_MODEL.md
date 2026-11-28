# KPH OptiMind — Mathematical Optimization Model

## 1. Overview

The core prescriptive model is a **Multi-Period Coordinated Procurement, Production, Inventory, and Order-Fulfillment MILP** implemented in `backend/app/or_engine/` using **Pyomo + HiGHS (`highspy`)** (with optional OR-Tools interface).

All decisions are governed by **hard physical, regulatory, and financial constraints**. The solver **never** silently relaxes hard constraints.

---

## 2. Index Sets

- $P$: Finished pharmaceutical products ($p \in P$)
- $R$: Raw materials / APIs / excipients / packaging ($r \in R$)
- $S$: Qualified suppliers ($s \in S$)
- $L$: Production lines ($l \in L$)
- $W$: Warehouses / storage facilities ($w \in W$, with storage condition $c \in \{\text{AMBIENT}, \text{COLD}\}$ zones)
- $T$: Discrete planning periods $\{0, 1, \dots, H-1\}$ (default $H = 7$ days)
- $O$: Customer orders ($o \in O$)

---

## 3. Input Parameters

| Symbol | Description | Units |
|---|---|---|
| $d_{o}, p_o, t^{\text{due}}_o, \pi_o$ | Order $o$ quantity, product, due period, backorder/unfulfilled penalty | units, period, $/unit |
| $D_{p,t}$ | Forecasted/aggregated base demand for product $p$ in period $t$ (when not order-indexed) | units |
| $\text{bom}_{p,r}$ | Quantity of raw material $r$ required per unit of product $p$ | kg or units |
| $c^{\text{proc}}_{r,s}, L_{r,s}, \text{MOQ}_{r,s}, \text{cap}^{\text{sup}}_{r,s,t}$ | Unit procurement cost, lead time (periods), minimum order quantity, supplier period availability | $/unit, days, units |
| $B$ | Total available purchasing budget across horizon | $ |
| $\text{rate}_{p,l}, c^{\text{prod}}_{p,l}, c^{\text{setup}}_{p,l}, \text{compat}_{p,l}$ | Production rate (units/hr), unit cost, batch setup cost, line compatibility $\in \{0,1\}$ | units/hr, $, bool |
| $H^{\text{reg}}_{l,t}, H^{\text{ot}}_{l,t}, c^{\text{ot}}_l$ | Regular hours, max overtime hours, overtime cost/hr on line $l$ in period $t$ | hours, $/hr |
| $I^{\text{init}}_{p,w}, M^{\text{init}}_{r,w}$ | Initial usable inventory of product $p$ / raw material $r$ at warehouse $w$ (plus initial lot expiry schedule) | units |
| $\text{cond}_p, \text{cond}_r$ | Required storage condition ($\text{AMBIENT}$ or $\text{COLD}$) | enum |
| $\text{cap}^{\text{wh}}_{w,c}$ | Storage capacity of warehouse $w$ for condition $c$ | volume/pallet units |
| $\text{vol}_p, \text{vol}_r$ | Storage footprint per unit | volume/unit |
| $h_p, h_r$ | Holding cost per unit per period | $/unit/period |
| $\text{shelf}_p, \text{shelf}_r$ | Maximum shelf life (periods) from production/receipt | periods |
| $c^{\text{waste}}_p, c^{\text{waste}}_r$ | Disposal / expiration waste cost per expired unit | $/unit |
| $c^{\text{trans}}_{w}$ | Distribution / transport cost per shipped unit from warehouse $w$ | $/unit |
| $\lambda_{\text{cost}}, \lambda_{\text{service}}, \lambda_{\text{waste}}$ | Configurable objective weights (default $1.0$) | dimensionless |

---

## 4. Decision Variables

- $x_{p,l,t} \ge 0$: Quantity of product $p$ produced on line $l$ in period $t$ (continuous or integer as configured).
- $y_{p,l,t} \in \{0, 1\}$: Binary setup indicator ($1$ if product $p$ is produced on line $l$ in period $t$).
- $\text{ot}_{l,t} \in [0, H^{\text{ot}}_{l,t}]$: Overtime hours used on line $l$ in period $t$.
- $q_{r,s,t} \ge 0$: Quantity of raw material $r$ ordered from supplier $s$ in period $t$.
- $z_{r,s,t} \in \{0, 1\}$: Binary order placement indicator (enforces $\text{MOQ}_{r,s}$).
- $I_{p,w,t} \ge 0$: Ending usable inventory of product $p$ at warehouse $w$ in period $t$.
- $M_{r,w,t} \ge 0$: Ending usable inventory of raw material $r$ at warehouse $w$ in period $t$.
- $a_{o,w,t} \ge 0$: Quantity allocated from warehouse $w$ to customer order $o$ in period $t$ ($t \le t^{\text{due}}_o$ for on-time, or penalized late/unfulfilled).
- $u_o \ge 0$: Unfulfilled quantity for customer order $o$ (only permitted if order policy `allow_partial_or_backorder` is enabled; otherwise fixed to $0$).
- $e^{\text{prod}}_{p,w,t} \ge 0, e^{\text{mat}}_{r,w,t} \ge 0$: Units expiring in period $t$ (tracked via age-cohort / initial-expiry balance).

---

## 5. Objective Function

Minimize weighted total operational cost:

$$\min Z = \lambda_{\text{cost}} \left( C_{\text{proc}} + C_{\text{prod}} + C_{\text{setup}} + C_{\text{ot}} + C_{\text{hold}} + C_{\text{trans}} \right) + \lambda_{\text{waste}} C_{\text{waste}} + \lambda_{\text{service}} C_{\text{backorder}}$$

Where:
- $C_{\text{proc}} = \sum_{r,s,t} c^{\text{proc}}_{r,s} \, q_{r,s,t}$
- $C_{\text{prod}} = \sum_{p,l,t} c^{\text{prod}}_{p,l} \, x_{p,l,t}$
- $C_{\text{setup}} = \sum_{p,l,t} c^{\text{setup}}_{p,l} \, y_{p,l,t}$
- $C_{\text{ot}} = \sum_{l,t} c^{\text{ot}}_l \, \text{ot}_{l,t}$
- $C_{\text{hold}} = \sum_{p,w,t} h_p \, I_{p,w,t} + \sum_{r,w,t} h_r \, M_{r,w,t}$
- $C_{\text{trans}} = \sum_{o,w,t} c^{\text{trans}}_w \, a_{o,w,t}$
- $C_{\text{waste}} = \sum_{p,w,t} c^{\text{waste}}_p \, e^{\text{prod}}_{p,w,t} + \sum_{r,w,t} c^{\text{waste}}_r \, e^{\text{mat}}_{r,w,t}$
- $C_{\text{backorder}} = \sum_{o \in O} \pi_o \, u_o$

---

## 6. Mandatory Constraints (Phased Implementation in Stage 3)

### Phase 3A — Core Flow & Financial Feasibility
1. **Line Compatibility & Big-M Setup Linking**:
   $x_{p,l,t} \le M_{p,l,t} \cdot y_{p,l,t}$ and $y_{p,l,t} = 0$ if $\text{compat}_{p,l} = 0$.
2. **Production Line Capacity**:
   $\sum_{p \in P} \frac{x_{p,l,t}}{\text{rate}_{p,l}} \le H^{\text{reg}}_{l,t} + \text{ot}_{l,t} \quad \forall l, t$.
3. **Raw Material Balance & Supplier Lead Time**:
   Receipts in period $t$ come from orders placed at $t - L_{r,s} \ge 0$ (plus scheduled in-transit POs arriving at $t$):
   $\sum_{w} M_{r,w,t} = \sum_{w} M_{r,w,t-1} + \sum_{s: t - L_{r,s} \ge 0} q_{r,s,t-L_{r,s}} + \text{in\_transit}_{r,t} - \sum_{p,l} \text{bom}_{p,r} x_{p,l,t} - \sum_{w} e^{\text{mat}}_{r,w,t} \quad \forall r, t$.
4. **Supplier MOQ & Availability**:
   $\text{MOQ}_{r,s} \cdot z_{r,s,t} \le q_{r,s,t} \le \text{cap}^{\text{sup}}_{r,s,t} \cdot z_{r,s,t} \quad \forall r,s,t$.
5. **Purchasing Budget**:
   $\sum_{r,s,t} c^{\text{proc}}_{r,s} \, q_{r,s,t} \le B$.

### Phase 3B — Inventory, Storage Conditions, Shelf Life & Deadlines
6. **Finished Goods Inventory Balance**:
   $I_{p,w,t} = I_{p,w,t-1} + \text{prod\_to\_wh}_{p,w,t} - \sum_{o: p_o=p} a_{o,w,t} - e^{\text{prod}}_{p,w,t} \quad \forall p,w,t$ (with $\sum_w \text{prod\_to\_wh}_{p,w,t} = \sum_l x_{p,l,t}$).
7. **Storage Condition Compatibility**:
   Only warehouses $w$ with available zone condition $c = \text{cond}_p$ (or $\text{cond}_r$) may hold item $p$ (or $r$); otherwise $I_{p,w,t} = 0$ (or $M_{r,w,t} = 0$).
8. **Warehouse Zone Capacity (Ambient & Cold Chain)**:
   $\sum_{p: \text{cond}_p=c} \text{vol}_p I_{p,w,t} + \sum_{r: \text{cond}_r=c} \text{vol}_r M_{r,w,t} \le \text{cap}^{\text{wh}}_{w,c} \quad \forall w, c, t$.
9. **Customer Order Fulfillment & Delivery Deadlines**:
   $\sum_{w} \sum_{t \le t^{\text{due}}_o} a_{o,w,t} + u_o = d_o \quad \forall o \in O$ (and $a_{o,w,t} = 0$ for $t > t^{\text{due}}_o$ if strict deadline, with $u_o = 0$ for mandatory orders).
10. **Expiration & Shelf-Life Constraints**:
    Initial batches expiring at period $t_{\text{exp}}$ cannot be consumed or carried past $t_{\text{exp}}$; unused portion flows into $e^{\text{mat}}_{r,w,t_{\text{exp}}}$ or $e^{\text{prod}}_{p,w,t_{\text{exp}}}$. Newly produced/received batches respect $\text{shelf}_p, \text{shelf}_r$ via age-cohort tracking.

---

## 7. Solver Statuses & Infeasibility Handling

Every run explicitly returns one of:
- `OPTIMAL`: Proven global optimum within MIP gap tolerance.
- `FEASIBLE`: Valid incumbent found (e.g., time limit reached), gap reported.
- `INFEASIBLE`: No solution satisfies all hard constraints. A **separate diagnostic check** runs pre-solve bound checks + slack-probing diagnostic model (leaving the primary solution unrelaxed and marked `INFEASIBLE`) to list exact conflicting constraints (e.g., `"Purchasing budget $18,000 insufficient for minimum API procurement"`, `"Cold-chain capacity at WH-2 exceeded in period 3"`, `"Lead time for Supplier S2 exceeds order deadline for ORD-004"`).
- `UNKNOWN`: Solver error, timeout without incumbent, or numerical issue.
