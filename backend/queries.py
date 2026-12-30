"""SELECT queries over the precomputed tables. No XM calls, no aggregation."""
from datetime import date

from psycopg import sql

# Dataset name -> column that identifies each series (None = one row per date).
# Tables are named <dataset>_daily and <dataset>_monthly.
DATASETS = {
    "demand": None,
    "inflow_system": None,
    "inflow_region": "region",
    "inflow_relevant": "river",
    "volume_system": None,
    "volume_relevant": "reservoir",
    "volume_region": "region",
    "spot": None,
    "generation_technology": "technology",
    "generation_relevant": "resource_code",
}


def fetch_rows(conn, dataset: str, period: str, start: date, end: date) -> list[dict]:
    """Rows of one table between two dates (inclusive). period: 'daily' or 'monthly'."""
    group = DATASETS[dataset]  # KeyError for anything not in the list above
    order = [sql.Identifier("t", "date")] + ([sql.Identifier("t", group)] if group else [])
    # Resource codes mean little to readers, so add the name and technology.
    named = dataset == "generation_relevant"
    query = sql.SQL("SELECT t.*{extra} FROM {table} t {join} "
                    "WHERE t.date BETWEEN %s AND %s ORDER BY {order}").format(
        extra=sql.SQL(", c.resource_name, c.technology" if named else ""),
        table=sql.Identifier(f"{dataset}_{period}"),
        join=sql.SQL("LEFT JOIN catalog_resources c USING (resource_code)" if named else ""),
        order=sql.SQL(", ").join(order),
    )
    return conn.execute(query, (start, end)).fetchall()


def fetch_status(conn) -> dict:
    """Latest observation date and latest updater result for each dataset."""
    has_log = conn.execute("SELECT to_regclass('table_update_log') AS t").fetchone()["t"]
    last_updates = {}
    if has_log:
        rows = conn.execute(
            "SELECT DISTINCT ON (table_name) table_name, finished_at, status, message "
            "FROM table_update_log ORDER BY table_name, log_id DESC").fetchall()
        last_updates = {row.pop("table_name"): row for row in rows}
    result = {}
    for dataset in DATASETS:
        table = f"{dataset}_daily"
        latest = conn.execute(
            sql.SQL("SELECT MAX(date) AS d FROM {}").format(sql.Identifier(table))).fetchone()["d"]
        result[dataset] = {"latest_date": latest, "last_update": last_updates.get(table)}
    return result
