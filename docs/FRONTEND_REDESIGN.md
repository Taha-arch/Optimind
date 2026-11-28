# Frontend Redesign

## Design system

The interface uses a deep navy canvas, a slightly lighter fixed navigation rail, and raised panels with restrained borders. Blue is used for primary actions and navigation; green, amber, red, and purple distinguish positive, warning, critical, and AI-related states. Typography, compact spacing, panel radii, chart colors, tables, forms, and status badges share a small set of CSS tokens and component styles in `frontend/src/app/globals.css`.

The shell keeps the simulated-data boundary visible throughout the app. It presents the current route, API connectivity, operational-alert access, and the fixed seven-day planning context. The sidebar can collapse on desktop and becomes a dismissible drawer on small screens.

## Shared components

`frontend/src/components/ui.tsx` provides:

- Panels and section headings
- KPI metric cards and status badges
- Alert and insight cards, data tables, and chart frames
- Empty, loading, skeleton, and error states
- A confirmation dialog for governance decisions
- A reusable filter-select primitive; no route renders it because the existing API has no filter parameters.

Existing page workflows continue to use their existing API queries and mutations. Common styling is applied through shared components and scoped dark-theme utility overrides rather than rewriting the page workflows.

## Pages redesigned

| Route | Page |
| --- | --- |
| `/` | Command Center |
| `/demand` | Demand & Orders |
| `/procurement` | Procurement |
| `/production` | Production Planning |
| `/inventory` | Inventory & Warehouse |
| `/optimization` | Optimization Lab |
| `/scenarios` | Simulations |
| `/copilot` | Knowledge Hub / Operations Copilot |
| `/governance` | Governance |

The Command Center presents customer-order count, order-risk context, production-capacity context, inventory-batch count, and in-transit procurement spend. It also brings together API/service health, returned alerts, persisted optimization and scenario activity, demand history, and optimization runs. It does not derive unavailable totals or invent historical comparisons. Inventory valuation, at-risk order count, production utilization, and total procurement expenditure are not currently exposed by the API; their cards show an unavailable value and explain the closest available measure.

The AI insights panel explicitly reports when no agent-generated insight is available. It does not relabel operational alerts, forecasts, or placeholder text as AI output.

## Existing functionality preserved

- The existing Next.js App Router pages and API contracts remain in place.
- Demand, procurement, production, inventory, optimization, scenario, Copilot, and governance workflows continue to use their existing backend integrations.
- Optimization and Copilot actions remain connected to their existing mutations; no backend or business logic was added for this redesign.
- Governance approval and rejection still record review decisions only. A confirmation step now precedes the existing mutation.
- The sidebar, alert link, page links, collapse control, and mobile drawer are functional.

## Known limitations

- The app has no existing global-search or help feature, user authentication/profile, Settings route, or general date/filter API. The redesign does not add decorative controls or fake user functionality; the planning horizon shown is the existing fixed seven-day context.
- Operational metrics and AI insights depend on backend data. Missing metrics are labeled unavailable, and empty/error/loading states are shown where data is absent or a request fails.
- Table sorting and pagination were not added because the current page tables do not expose those behaviors.
- The existing pages share a large operations component; the redesign preserves that structure instead of changing the frontend architecture.

## Recommended next phase

If needed, add real search, user/settings, date-range filtering, metric endpoints, and sortable/paginated tables as separately scoped product/API work. Those capabilities should be connected to real services and data rather than represented by frontend-only controls.

## Validation

- `npm run typecheck` — passed.
- `npm run build` — passed; all nine application routes were generated.
- `docker compose build frontend` — passed; the updated frontend container is running at `http://localhost:3000`.
- Backend `/health` — returned `ok`; the API-connected dashboard displayed the loaded synthetic data.
- Browser checks — all nine routes loaded at 1440px, 820px, and 390px widths without document-level horizontal overflow. Desktop sidebar collapse and mobile drawer navigation worked; no new console errors occurred during route checks.
