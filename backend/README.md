# API

FastAPI service that reads PostgreSQL and serves the dashboard. Run it from the repo root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --reload
```

`requirements.txt` holds only what the API needs. Never import ingestion code here: `pydataxm` patches asyncio (via `nest_asyncio`), which breaks FastAPI in the same process. For the same reason, run the test files separately.

## Endpoints

Interactive docs: <http://127.0.0.1:8000/docs>

| Endpoint | Returns |
|---|---|
| `GET /api/v1/health` | The application is running |
| `GET /api/v1/status` | Latest date and last updater result per dataset |
| `GET /api/v1/data` | Daily and monthly records per dataset |

`/data` accepts `start`, `end` (YYYY-MM-DD) and a repeatable `dataset`. By default it returns every dataset for the last 180 days.
Example: `/api/v1/data?start=2026-11-01&dataset=demand&dataset=spot`

```json
{
  "start": "2026-11-01", "end": "2026-12-29", "units": {},
  "daily":   {"demand": [{"date": "2026-11-01", "demand_gwh": 0}], "spot": []},
  "monthly": {"demand": [{"date": "2026-11-01", "demand_gwh": 0, "is_complete": true}], "spot": []}
}
```

Datasets: `demand`, `inflow_system`, `inflow_region`, `inflow_relevant`, `volume_system`, `volume_relevant`, `volume_region`, `spot`, `generation_technology`, `generation_relevant`.

`inflow_relevant` has eight rivers plus `TOTAL GUAVIO`, the sum of `GUAVIO`, `DESV. BATATAS` and `DESV. CHIVOR`. The three parts are also listed, so do not add up all the rivers. Rivers that XM omits because they had no inflow are stored as 0.

Monthly records are dated on the 1st. `is_complete: false` marks a partial month: do not present it as a full one.

`/status` and `/data` require the header `X-API-Key`, checked against the `API_KEY` environment variable. Without `API_KEY` set, they return 503. `/health` is open.
