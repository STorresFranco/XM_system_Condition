# Dashboard

Next.js app with two boards in Spanish: **Resumen del sistema** (`/`) and **Aportes y embalses** (`/hydro`).

```text
Browser → /api/dashboard (this app's server, adds the API key) → FastAPI → PostgreSQL
```

## Run

Needs Node.js 22.18 or later. From this folder:

```powershell
npm install
Copy-Item .env.example .env.local   # then fill in both values
npm run dev                         # http://localhost:3000
```

| Command | What it does |
|---|---|
| `npm test` | Tests the calculations |
| `npm run typecheck` / `npm run lint` | Checks the code |
| `npm run build`, then `npm start` | Production version |

## Hosting

Any host that runs a Next.js **server** works; a static-only host does not. Set two server variables:

| Variable | Value |
|---|---|
| `BACKEND_URL` | Address of the FastAPI service, without `/api/v1` |
| `API_KEY` | The same key the backend uses |

Never prefix them with `NEXT_PUBLIC_`, and never put the key in an online editor whose projects visitors can open or run.

## Where things are

- `lib/analytics.ts`: every calculation (KPIs, averages, monthly buckets). No React, covered by `tests/`.
- `lib/mappings.ts`: names, order and colors of regions, rivers, reservoirs and technologies.
- `components/DashboardProvider.tsx`: filters and data, shared by both boards and mirrored in the URL.
- `app/api/dashboard/route.ts`: the only code that talks to the backend.

## Rules worth knowing

- XM first publishes the newest demand far too low. Days below 70 % of that day's generation are **provisional**: drawn dashed, and left out of the KPI and the 7-day average.
- KPIs compare the latest daily value with the mean of the ten calendar days before it, also in monthly view.
- The `GWh | %MH` filter changes the unit of every inflow chart (`aportes=mh` in the URL). KPIs and tables do not change.
- Whole months use the stored monthly value; months cut by the selected dates are recalculated from their days and marked as partial.
- `TOTAL GUAVIO` is shown instead of its three parts, so nothing is counted twice.
