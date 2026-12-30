# Ingestion

Run both scripts from the repo root; `data/` and `logs/` are created there and are not committed.

## `backfill_xm.py`: historical CSVs

```powershell
python ingestion\backfill_xm.py
```

Fetches about six months from XM, one request at a time and at most 30 days per request. Writes CSVs, a manifest and the raw cache to `data/foundation/`. It does **not** write to PostgreSQL. For a new database, run `database/schema.sql` and import these CSVs.

## `update_database.py`: incremental PostgreSQL update

```powershell
python ingestion\update_database.py
```

Needs `DATABASE_URL` (environment variable or `.env` in the repo root) and tables that already contain data. For each daily table it:

1. Requests from 7 days before the latest stored date up to today (`--overlap-days`).
2. Inserts new rows and updates revised ones. The only rows it deletes are `UNKNOWN` generation rows that XM's catalogue has since resolved, so nothing is counted twice.
3. Recalculates the affected months from the full daily data, in the same transaction.
4. Logs the result to `table_update_log` and `logs/table_updates.csv`.

Statuses: `SUCCESS`, `NO_CHANGES`, `NO_DATA` (XM has not published yet), `FAILED`. The script exits with code 1 if any table failed.

`Gene/Recurso` is slow; let it finish. Corrections older than the overlap need a larger `--overlap-days`.
