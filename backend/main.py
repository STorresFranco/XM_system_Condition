"""FastAPI entrypoint: read-only access to the XM system condition database.

Run from the repo root:  python -m uvicorn main:app --app-dir backend --reload
Interactive docs:        http://127.0.0.1:8000/docs
"""
import logging
import os
import secrets
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from database import get_connection
from queries import DATASETS, fetch_rows, fetch_status

LOG = logging.getLogger("uvicorn.error")
CO_TZ = timezone(timedelta(hours=-5))
DEFAULT_DAYS = 180
UNITS = {"energy": "GWh", "price": "COP/kWh", "ratio": "fraction (1.0 = 100%)"}

DatasetName = Enum("DatasetName", {name: name for name in DATASETS}, type=str)
Connection = Annotated[psycopg.Connection, Depends(get_connection)]

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(key: Annotated[str | None, Depends(api_key_header)]):
    """Reject the request unless it carries the secret key."""
    expected = os.getenv("API_KEY")
    if not expected:
        raise HTTPException(503, "API key is not configured")
    if not key or not secrets.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(401, "Invalid or missing API key")


app = FastAPI(title="XM System Condition API", version="1.0.0")
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.exception_handler(psycopg.Error)
def database_error(request, exc):
    """Log the detail on the server; never send connection details to the client."""
    LOG.error("Database error on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.get("/api/v1/health")
def health():
    """Server health check. Returns 200 if the server is running."""
    return {"status": "Server is alive!!!"}


@app.get("/api/v1/status", dependencies=[Depends(require_api_key)])
def status(conn: Connection):
    """Data freshness and latest updater result per dataset."""
    return {"datasets": fetch_status(conn)}


@app.get("/api/v1/data", dependencies=[Depends(require_api_key)])
def data(
    conn: Connection,
    start: Annotated[date | None, Query(description=f"Default: {DEFAULT_DAYS} days before end")] = None,
    end: Annotated[date | None, Query(description="Default: today in Colombia")] = None,
    dataset: Annotated[list[DatasetName] | None, Query(description="Repeat to pick several. Default: all")] = None,
):
    """Daily and monthly records, grouped by dataset.

    Monthly records are dated on the 1st, so the month containing `start` is
    included whole. Check `is_complete` before presenting a month as final.
    """
    end = end or datetime.now(CO_TZ).date()
    try:
        start = start or end - timedelta(days=DEFAULT_DAYS)
    except OverflowError:
        raise HTTPException(422, "end is too early")
    if start > end:
        raise HTTPException(422, "start must not be after end")
    names = [d.value for d in dataset] if dataset else list(DATASETS)
    return {
        "start": start,
        "end": end,
        "units": UNITS,
        "daily": {n: fetch_rows(conn, n, "daily", start, end) for n in names},
        "monthly": {n: fetch_rows(conn, n, "monthly", start.replace(day=1), end) for n in names},
    }
