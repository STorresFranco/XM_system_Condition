# XM System Condition

Indicators for Colombia's electricity market: XM API → Python ingestion → PostgreSQL → FastAPI → Next.js dashboard.

```text
backend/            FastAPI app: main.py (entrypoint), database.py, queries.py
ingestion/          XM backfill and incremental updater (see ingestion/README.md)
database/schema.sql PostgreSQL tables
tests/              Offline tests (no XM or database needed)
frontend/           Next.js dashboard (see frontend/README.md)
```

## Setup (PowerShell, from the repo root)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env   # then fill in DATABASE_URL
```

Run the test files separately: `pydataxm` patches asyncio (via `nest_asyncio`), which breaks FastAPI in the same process. For the same reason, never import ingestion code from the API.

`backend/requirements.txt` holds only what the API needs; `ingestion/requirements.txt` only what the scripts need.

## Run

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --reload  # API
.\.venv\Scripts\python.exe ingestion\update_database.py      # Update data
.\.venv\Scripts\python.exe tests\test_api.py               # API tests
.\.venv\Scripts\python.exe tests\test_backfill_offline.py  # Ingestion tests
.\.venv\Scripts\python.exe tests\test_update_offline.py    # Updater tests
```

## API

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
