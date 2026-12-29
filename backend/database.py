"""Read-only PostgreSQL connection for the API."""
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

# Local development only; real environment variables take precedence.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def get_connection():
    """FastAPI dependency: one short-lived connection per request.

    PostgreSQL itself rejects writes on this connection. REPEATABLE READ gives
    every query in a request the same snapshot, so daily and monthly tables
    agree even while the updater is running.
    """
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set (see .env.example)")
    with psycopg.connect(url, row_factory=dict_row, connect_timeout=10) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        yield conn
