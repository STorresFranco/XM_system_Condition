"""Incremental XM -> PostgreSQL updater.

Run AFTER the six-month foundation CSVs have been imported into PostgreSQL.

    python update_database.py
    python update_database.py --as-of 2026-11-25 --overlap-days 7

Design: one synchronous XM call at a time; seven-day overlap; PostgreSQL
upserts; rebuild monthly results from ALL stored daily data in touched months.
Each table runs in its own transaction and writes an easy-to-read log entry.
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from requests.exceptions import RequestException, SSLError
from dotenv import load_dotenv

# Reuse the tested synchronous XM HTTP client and transformation helpers.
# Keep this file beside backfill_xm.py.
from backfill_xm import (
    CO_TZ, KWH_PER_GWH, SCHEMAS, RIVER_TO_REGION,
    RELEVANT_RESERVOIRS, EXCLUDED_PARTIAL_RESERVOIR_CODES,
    RELEVANT_COMPANY_CODE, RELEVANT_EXTRA_RESOURCE_NAMES,
    RELEVANT_EXCLUDED_RESOURCE_NAMES, SimpleXMClient, build_catalogs,
    coverage, fetch_window_dates, fix_date_column, month_start, monthly_latest,
    monthly_sum, ratio, relevant_inflows, xm_hours, xm_values,
)

LOG = logging.getLogger("xm_update")
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env")  # Repo-root .env; does not override real environment variables.


def progress(message=""):
    """Simple, immediately visible terminal progress (including on Windows)."""
    print(message, flush=True)


# Each daily table is updated INDEPENDENTLY. Dependencies are XM metrics.
# A missing metric prevents only its own dependent table from updating.
DATASETS = {
    "demand_daily": [("DemaReal", "Sistema")],
    "inflow_system_daily": [("AporEner", "Sistema"), ("AporEnerMediHist", "Sistema"), ("PorcApor", "Sistema")],
    "inflow_region_daily": [("AporEner", "Rio"), ("AporEnerMediHist", "Rio")],
    "inflow_relevant_daily": [("AporEner", "Rio"), ("AporEnerMediHist", "Rio")],
    "volume_system_daily": [("PorcVoluUtilDiar", "Sistema"), ("VoluUtilDiarEner", "Embalse"), ("CapaUtilDiarEner", "Embalse")],
    "volume_relevant_daily": [("PorcVoluUtilDiar", "Embalse"), ("VoluUtilDiarEner", "Embalse"), ("CapaUtilDiarEner", "Embalse")],
    "volume_region_daily": [("VoluUtilDiarEner", "Embalse"), ("CapaUtilDiarEner", "Embalse")],
    "spot_daily": [("PrecBolsNaci", "Sistema")],
    "generation_technology_daily": [("Gene", "Recurso")],
    "generation_relevant_daily": [("Gene", "Recurso")],
}
CATALOG_REQUIRED = {"volume_system_daily", "volume_relevant_daily", "volume_region_daily",
                    "generation_technology_daily", "generation_relevant_daily"}

LOG_COLUMNS = ["finished_at", "table_name", "requested_start", "requested_end", "status",
               "rows_received", "rows_inserted", "rows_updated", "dates_added", "dates_revised", "message"]


# ------------------------------- 1. XM API ---------------------------------
def fetch_metric(client, metric, entity, start, end, delay, attempts):
    """Sequential <=30-day calls. Empty data is NOT a network failure.

    An empty window may be normal (metric not published yet). Keep other
    non-empty windows and let the table's log report the coverage gap.
    """
    pieces = []
    windows = list(fetch_window_dates(start, end, 30))
    for index, (a, b) in enumerate(windows, start=1):
        progress(f"    XM [{index}/{len(windows)}] {metric}/{entity}: {a} -> {b}")
        for attempt in range(1, attempts + 1):
            try:
                if attempt > 1:
                    progress(f"      Retry {attempt}/{attempts} ...")
                frame = client.request_data(metric, entity, a, b)
                break
            except SSLError:
                raise  # Never suppress TLS/certificate issues.
            except (RequestException, ConnectionError, TimeoutError) as exc:
                if attempt == attempts:
                    raise RuntimeError(f"XM request failed: {metric}/{entity} {a}..{b}") from exc
                LOG.warning("Retry %s/%s for %s/%s", attempt, attempts, metric, entity)
                time.sleep(attempt)
        if not frame.empty:
            frame = fix_date_column(frame, is_catalog=(metric in {"ListadoRecursos", "ListadoEmbalses"}))
            if "Date" in frame and metric not in {"ListadoRecursos", "ListadoEmbalses"}:
                if not frame["Date"].between(pd.Timestamp(a), pd.Timestamp(b)).all():
                    raise ValueError(f"Unexpected dates from XM for {metric}/{entity}")
            pieces.append(frame)
        if frame.empty:
            progress("      -> 0 rows (not yet published or no observations)")
        else:
            dates = pd.to_datetime(frame["Date"]).dt.date if "Date" in frame else None
            coverage_text = (f" | available: {dates.min()} -> {dates.max()}" if dates is not None else "")
            progress(f"      -> {len(frame):,} rows{coverage_text}")
        LOG.info("XM %-24s %-8s %s to %s: %s rows", metric, entity, a, b, len(frame))
        if delay:
            time.sleep(delay)
    return pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame()


def load_catalogs(client, last_day, delay, attempts):
    """Refresh lookup data so new resources can be classified."""
    progress("\n[CATALOGUES] Fetching XM resource and reservoir catalogues...")
    resources = fetch_metric(client, "ListadoRecursos", "Sistema", last_day, last_day, delay, attempts)
    reservoirs = fetch_metric(client, "ListadoEmbalses", "Sistema", last_day, last_day, delay, attempts)
    if resources.empty or reservoirs.empty:
        raise ValueError("One or both XM catalogues are empty")
    result = build_catalogs(resources, reservoirs)
    progress(f"[CATALOGUES] Ready: {len(result['catalog_resources']):,} resources; "
             f"{len(result['catalog_reservoirs']):,} reservoirs")
    return result


# -------------------------- 2. Daily calculations --------------------------
def transform_daily(table, raw, catalogs):
    """Same business formulas and units as backfill_xm.py (GWh, COP/kWh)."""
    if table == "demand_daily":
        source = raw[("DemaReal", "Sistema")]
        hours = xm_hours(source)
        return pd.DataFrame({"date": source["Date"],
                             "demand_gwh": hours.sum(axis=1, min_count=1) / KWH_PER_GWH,
                             "hours_observed": hours.notna().sum(axis=1)})

    if table == "inflow_system_daily":
        actual = xm_values(raw[("AporEner", "Sistema")], gwh=True).rename(columns={"Date": "date", "Value": "inflow_gwh"})
        hist = xm_values(raw[("AporEnerMediHist", "Sistema")], gwh=True).rename(columns={"Date": "date", "Value": "historical_mean_gwh"})
        reported = xm_values(raw[("PorcApor", "Sistema")]).rename(columns={"Date": "date", "Value": "reported_ratio"})
        result = actual.merge(hist, on="date", validate="one_to_one").merge(reported, on="date", how="left", validate="one_to_one")
        result["inflow_ratio"] = ratio(result["inflow_gwh"], result["historical_mean_gwh"])
        return result

    if table == "inflow_region_daily":
        def regional(metric):
            rivers = xm_values(raw[(metric, "Rio")], ["Name"], gwh=True)
            rivers["region"] = rivers["Name"].map(RIVER_TO_REGION)
            unknown = set(rivers["Name"].dropna()) - set(RIVER_TO_REGION)
            if unknown:
                LOG.warning("%s: excluded unmapped rivers: %s", metric, sorted(unknown))
            return (rivers.dropna(subset=["region"]).rename(columns={"Date": "date"})
                    .groupby(["date", "region"], as_index=False)["Value"].sum(min_count=1))
        actual = regional("AporEner").rename(columns={"Value": "inflow_gwh"})
        hist = regional("AporEnerMediHist").rename(columns={"Value": "historical_mean_gwh"})
        result = actual.merge(hist, on=["date", "region"], validate="one_to_one")
        result["inflow_ratio"] = ratio(result["inflow_gwh"], result["historical_mean_gwh"])
        return result

    if table == "inflow_relevant_daily":
        return relevant_inflows(raw[("AporEner", "Rio")], raw[("AporEnerMediHist", "Rio")])

    if table.startswith("volume_"):
        reservoir_catalog = catalogs["catalog_reservoirs"]
        useful = xm_values(raw[("VoluUtilDiarEner", "Embalse")], ["Name"], gwh=True).rename(
            columns={"Date": "date", "Name": "reservoir", "Value": "volume_gwh"})
        capacity = xm_values(raw[("CapaUtilDiarEner", "Embalse")], ["Name"], gwh=True).rename(
            columns={"Date": "date", "Name": "reservoir", "Value": "capacity_gwh"})
        balance = useful.merge(capacity, on=["date", "reservoir"], validate="one_to_one")

        if table == "volume_system_daily":
            reported = xm_values(raw[("PorcVoluUtilDiar", "Sistema")]).rename(columns={"Date": "date", "Value": "system_ratio"})
            allowed = reservoir_catalog.loc[~reservoir_catalog["reservoir_code"].isin(EXCLUDED_PARTIAL_RESERVOIR_CODES), "reservoir"]
            selected = balance.loc[balance["reservoir"].isin(allowed)]
            partial = selected.groupby("date", as_index=False)[["volume_gwh", "capacity_gwh"]].sum(min_count=1)
            partial = partial.rename(columns={"volume_gwh": "partial_volume_gwh", "capacity_gwh": "partial_capacity_gwh"})
            partial["partial_ratio"] = ratio(partial["partial_volume_gwh"], partial["partial_capacity_gwh"])
            return reported.merge(partial, on="date", how="left", validate="one_to_one")

        if table == "volume_relevant_daily":
            reported = xm_values(raw[("PorcVoluUtilDiar", "Embalse")], ["Name"]).rename(
                columns={"Date": "date", "Name": "reservoir", "Value": "volume_ratio"})
            selected = reported.loc[reported["reservoir"].isin(RELEVANT_RESERVOIRS)]
            return (selected.merge(balance, on=["date", "reservoir"], how="left", validate="one_to_one")
                    .merge(reservoir_catalog[["reservoir", "reservoir_code"]], on="reservoir", how="left", validate="many_to_one"))

        joined = balance.merge(reservoir_catalog[["reservoir", "region"]], on="reservoir", how="inner", validate="many_to_one")
        result = joined.groupby(["date", "region"], as_index=False)[["volume_gwh", "capacity_gwh"]].sum(min_count=1)
        result["volume_ratio"] = ratio(result["volume_gwh"], result["capacity_gwh"])
        return result

    if table == "spot_daily":
        source = raw[("PrecBolsNaci", "Sistema")]
        hours = xm_hours(source)
        return pd.DataFrame({"date": source["Date"], "price_avg": hours.mean(axis=1),
                             "price_min": hours.min(axis=1), "price_max": hours.max(axis=1),
                             "hours_observed": hours.notna().sum(axis=1)})

    if table.startswith("generation_"):
        source = raw[("Gene", "Recurso")]
        hours = xm_hours(source)
        generation = pd.DataFrame({"date": source["Date"], "resource_code": source["Values_code"],
                                   "generation_gwh": hours.sum(axis=1, min_count=1) / KWH_PER_GWH})
        enriched = generation.merge(catalogs["catalog_resources"], on="resource_code", how="left", validate="many_to_one")
        if table == "generation_technology_daily":
            enriched["technology"] = enriched["technology"].fillna("UNKNOWN")
            return enriched.groupby(["date", "technology"], as_index=False)["generation_gwh"].sum(min_count=1)
        chosen = ((enriched["company_code"].eq(RELEVANT_COMPANY_CODE)
                   & ~enriched["resource_type"].eq("AUTOGENERADOR")
                   & ~enriched["resource_name"].isin(RELEVANT_EXCLUDED_RESOURCE_NAMES))
                  | enriched["resource_name"].isin(RELEVANT_EXTRA_RESOURCE_NAMES))
        return enriched.loc[chosen, ["date", "resource_code", "generation_gwh"]]

    raise ValueError(f"Unknown daily table: {table}")


# ------------------------ 3. Monthly calculations --------------------------
def transform_monthly(daily_table, daily, last_day):
    """Rebuild from complete daily database history in each affected month."""
    first_day = pd.Timestamp(daily["date"].min()).date().replace(day=1)
    monthly_table = daily_table.replace("_daily", "_monthly")
    groups = (["region"] if daily_table.endswith("_region_daily") else
              ["river"] if daily_table == "inflow_relevant_daily" else
              ["reservoir"] if daily_table == "volume_relevant_daily" else
              ["technology"] if daily_table == "generation_technology_daily" else
              ["resource_code"] if daily_table == "generation_relevant_daily" else [])

    if daily_table.startswith("volume_"):
        result = monthly_latest(daily, groups, first_day, last_day)
    elif daily_table == "demand_daily":
        result = monthly_sum(daily, [], ["demand_gwh"], first_day, last_day)
        bad = month_start(daily.loc[daily["hours_observed"] != 24, "date"])
        result.loc[result["date"].isin(bad), "is_complete"] = False
    elif daily_table.startswith("inflow_"):
        result = monthly_sum(daily, groups, ["inflow_gwh", "historical_mean_gwh"], first_day, last_day)
        result["inflow_ratio"] = ratio(result["inflow_gwh"], result["historical_mean_gwh"])
        if daily_table == "inflow_system_daily":
            data = daily.assign(date=month_start(daily["date"]))
            report = data.groupby("date", as_index=False)["reported_ratio"].mean()
            result = result.merge(report, on="date", validate="one_to_one")
    elif daily_table == "spot_daily":
        data = daily.assign(date=month_start(daily["date"]))
        result = data.groupby("date", as_index=False).agg(
            price_avg=("price_avg", "mean"), price_min=("price_min", "min"), price_max=("price_max", "max"))
        result = result.merge(coverage(daily, [], first_day, last_day), on="date", validate="one_to_one")
        bad = month_start(daily.loc[daily["hours_observed"] != 24, "date"])
        result.loc[result["date"].isin(bad), "is_complete"] = False
    else:
        result = monthly_sum(daily, groups, ["generation_gwh"], first_day, last_day)

    fields = SCHEMAS[monthly_table][0]
    return result[fields]


# -------------------------- 4. PostgreSQL helpers --------------------------
def latest_date(conn, table):
    with conn.cursor() as cur:
        cur.execute(sql.SQL("SELECT MAX(date) FROM {}").format(sql.Identifier(table)))
        return cur.fetchone()[0]


def read_daily_months(conn, table, affected_months):
    """Load every day of every touched month from PostgreSQL, not only overlap."""
    start = min(affected_months)
    last = max(m + pd.offsets.MonthEnd(1) for m in map(pd.Timestamp, affected_months)).date()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql.SQL("SELECT * FROM {} WHERE date BETWEEN %s AND %s ORDER BY date").format(sql.Identifier(table)),
                    (start, last))
        frame = pd.DataFrame(cur.fetchall())
    if not frame.empty:
        frame["date"] = pd.to_datetime(frame["date"])
    return frame


def upsert_rows(conn, table, frame):
    """INSERT new rows; UPDATE only changed rows. Return actual affected dates.

    One INSERT per row is intentional here: these are small daily incremental
    batches, so clarity matters more than bulk-loader complexity.
    """
    fields, keys = SCHEMAS[table]
    if frame.empty:
        return 0, 0, [], [], []
    frame = frame[fields].copy()
    if frame[keys].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError(f"{table}: missing or duplicate primary key")

    updates = [col for col in fields if col not in keys]
    query = sql.SQL("""INSERT INTO {table} ({columns}) VALUES ({placeholders})
        ON CONFLICT ({keys}) DO UPDATE SET {assignments}
        WHERE ({existing_values}) IS DISTINCT FROM ({new_values})
        RETURNING {return_key}""").format(
        table=sql.Identifier(table),
        columns=sql.SQL(", ").join(map(sql.Identifier, fields)),
        placeholders=sql.SQL(", ").join([sql.Placeholder()] * len(fields)),
        keys=sql.SQL(", ").join(map(sql.Identifier, keys)),
        assignments=sql.SQL(", ").join(sql.SQL("{} = EXCLUDED.{}").format(sql.Identifier(c), sql.Identifier(c)) for c in updates),
        existing_values=sql.SQL(", ").join(sql.SQL("{}.{}").format(sql.Identifier(table), sql.Identifier(c)) for c in updates),
        new_values=sql.SQL(", ").join(sql.SQL("EXCLUDED.{}").format(sql.Identifier(c)) for c in updates),
        return_key=sql.Identifier("date" if "date" in fields else keys[0]),
    )
    # Read only existing keys in the update date window to distinguish INSERT and UPDATE.
    with conn.cursor(row_factory=dict_row) as cur:
        if "date" in fields:
            start = pd.to_datetime(frame["date"]).min().date()
            end = pd.to_datetime(frame["date"]).max().date()
            cur.execute(sql.SQL("SELECT {} FROM {} WHERE date BETWEEN %s AND %s").format(
                sql.SQL(", ").join(map(sql.Identifier, keys)), sql.Identifier(table)), (start, end))
        else:
            # Catalogues have no date column.
            cur.execute(sql.SQL("SELECT {} FROM {}").format(
                sql.SQL(", ").join(map(sql.Identifier, keys)), sql.Identifier(table)))
        known = {tuple(r[k] for k in keys) for r in cur.fetchall()}

    inserted = updated = 0
    changed_dates, inserted_dates, revised_dates = [], [], []
    with conn.cursor() as cur:
        for row in frame.itertuples(index=False, name=None):
            vals = [None if pd.isna(v) else (v.item() if isinstance(v, np.generic) else v) for v in row]
            vals = [v.date() if isinstance(v, pd.Timestamp) else v for v in vals]
            record = dict(zip(fields, vals))
            cur.execute(query, vals)
            hit = cur.fetchone()  # None if conflicting row was unchanged.
            if hit is None:
                continue
            if "date" in fields:
                changed_dates.append(hit[0])
            if tuple(record[k] for k in keys) in known:
                updated += 1
                if "date" in fields:
                    revised_dates.append(hit[0])
            else:
                inserted += 1
                if "date" in fields:
                    inserted_dates.append(hit[0])
                known.add(tuple(record[k] for k in keys))
    return inserted, updated, changed_dates, inserted_dates, revised_dates


def delete_stale_unknown(conn, table, frame, dates):
    """Delete UNKNOWN rows on recalculated dates that no longer have any.

    Once XM catalogues a plant, its generation moves to the right technology.
    Keeping the old UNKNOWN row would count that generation twice.
    """
    unknown = frame.loc[frame["technology"].eq("UNKNOWN"), "date"]
    stale = sorted(set(dates) - set(pd.to_datetime(unknown).dt.date))
    if not stale:
        return []
    with conn.cursor() as cur:
        cur.execute(sql.SQL("DELETE FROM {} WHERE technology = 'UNKNOWN' AND date = ANY(%s) RETURNING date").format(
            sql.Identifier(table)), (stale,))
        return [row[0] for row in cur.fetchall()]


def ensure_log_table(conn):
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS table_update_log (
            log_id BIGSERIAL PRIMARY KEY,
            finished_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            table_name TEXT NOT NULL,
            requested_start DATE NOT NULL,
            requested_end DATE NOT NULL,
            status TEXT NOT NULL,
            rows_received INTEGER NOT NULL DEFAULT 0,
            rows_inserted INTEGER NOT NULL DEFAULT 0,
            rows_updated INTEGER NOT NULL DEFAULT 0,
            dates_added TEXT NOT NULL DEFAULT '',
            dates_revised TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT ''
        )""")
    conn.commit()


def write_log(conn, record, csv_path):
    """Log into PostgreSQL AND a human-readable local CSV.

    This is run only after the data transaction has committed or rolled back.
    """
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO table_update_log
            (table_name, requested_start, requested_end, status, rows_received,
             rows_inserted, rows_updated, dates_added, dates_revised, message)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            [record[col] for col in LOG_COLUMNS if col != "finished_at"])
    conn.commit()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    was_present = csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(fp, fieldnames=LOG_COLUMNS)
        if not was_present:
            writer.writeheader()
        writer.writerow(record)


def save_catalogs(conn, cats):
    """Update catalogue records before processing reservoir/generation metrics."""
    with conn.transaction():
        for table, frame in cats.items():
            upsert_rows(conn, table, frame)


# ------------------------------ 5. Main loop -------------------------------
def update_one(conn, client, table, cats, last_day, overlap_days, delay, attempts):
    max_day = latest_date(conn, table)
    start = (max_day or last_day) - timedelta(days=overlap_days)
    # The API accepts today's date, but the pipeline never inserts future dates.
    end = last_day
    start = min(start, end)
    progress(f"  Latest in DB: {max_day or 'EMPTY'}")
    progress(f"  Fetch window : {start} -> {end} ({overlap_days}-day overlap)")
    record = {"finished_at": "", "table_name": table, "requested_start": start,
              "requested_end": end, "status": "", "rows_received": 0,
              "rows_inserted": 0, "rows_updated": 0, "dates_added": "", "dates_revised": "", "message": ""}
    try:
        if max_day is None:
            raise ValueError(f"{table} is empty: run/import the six-month foundation first")
        raw = {}
        progress(f"  XM metrics   : {len(DATASETS[table])}")
        for metric_index, (metric, entity) in enumerate(DATASETS[table], start=1):
            progress(f"  Metric [{metric_index}/{len(DATASETS[table])}] {metric}/{entity}")
            raw[(metric, entity)] = fetch_metric(client, metric, entity, start, end, delay, attempts)
            if raw[(metric, entity)].empty:
                record["status"] = "NO_DATA"
                record["message"] = f"No observations yet for {metric}/{entity}; table unchanged"
                return record
        progress("  Transforming API responses to daily observations...")
        daily = transform_daily(table, raw, cats)
        if not daily.empty:
            observed = pd.to_datetime(daily["date"]).dt.date
            daily = daily.loc[(observed >= start) & (observed <= end)].copy()
        record["rows_received"] = len(daily)
        if not daily.empty:
            daily_dates = pd.to_datetime(daily["date"]).dt.date
            progress(f"  Daily rows   : {len(daily):,} | dates {daily_dates.min()} -> {daily_dates.max()}")
        if daily.empty:
            record["status"] = "NO_DATA"
            record["message"] = "No matching observations available yet; table unchanged"
            return record
        progress("  Upserting daily rows into PostgreSQL...")
        with conn.transaction():
            ins, upd, changed, added_dates, revised_dates = upsert_rows(conn, table, daily)
            removed = []
            if table == "generation_technology_daily":
                removed = delete_stale_unknown(conn, table, daily, set(daily_dates))
                changed += removed
                revised_dates += removed
            progress(f"  Daily upsert : {ins:,} new, {upd:,} revised, "
                     f"{len(daily) - ins - upd:,} unchanged")
            record["rows_inserted"] = ins
            record["rows_updated"] = upd
            record["dates_added"] = ", ".join(str(d) for d in sorted(set(added_dates))) if added_dates else "No new dates to add"
            record["dates_revised"] = ", ".join(str(d) for d in sorted(set(revised_dates))) if revised_dates else "None"
            if changed:
                affected = sorted({pd.Timestamp(d).date().replace(day=1) for d in changed})
                progress(f"  Monthly recalculation required for: {', '.join(map(str, affected))}")
                full_daily = read_daily_months(conn, table, affected)
                progress(f"  Reading complete months from DB: {len(full_daily):,} daily records")
                # IMPORTANT: recalculate monthly from the database, not the short API response.
                monthly = transform_monthly(table, full_daily, end)
                monthly = monthly.loc[pd.to_datetime(monthly["date"]).dt.date.isin(affected)]
                monthly_ins, monthly_upd, *_ = upsert_rows(
                    conn, table.replace("_daily", "_monthly"), monthly
                )
                if table == "generation_technology_daily":
                    delete_stale_unknown(conn, "generation_technology_monthly", monthly, affected)
                progress(f"  Monthly upsert: {monthly_ins:,} new, {monthly_upd:,} revised")
            else:
                progress("  Monthly recalculation unnecessary: daily data unchanged")
        record["status"] = "SUCCESS" if changed else "NO_CHANGES"
        record["message"] = (f"Daily + monthly synchronized through {end}" if changed
                             else "No new or revised rows; nothing to write")
        if removed:
            record["message"] += f"; removed {len(removed)} stale UNKNOWN row(s)"
    except Exception as exc:
        conn.rollback()
        record["status"] = "FAILED"
        record["message"] = f"{type(exc).__name__}: {exc}"[:400]
        LOG.exception("Failed updating %s", table)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, help="Simulated current Colombia date")
    parser.add_argument("--overlap-days", type=int, default=7, help="Days before max stored date to re-fetch")
    parser.add_argument("--delay", type=float, default=1.5, help="Seconds between XM requests")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--log-file", type=Path, default=Path("logs/table_updates.csv"))
    args = parser.parse_args(argv)
    if args.overlap_days < 0 or args.delay < 0 or args.attempts < 1:
        parser.error("overlap-days/delay must be >=0 and attempts >=1")
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        parser.error("DATABASE_URL environment variable is required")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
    last_day = (args.as_of or datetime.now(CO_TZ).date())  # XM will return only published dates.
    progress("=" * 72)
    progress("XM SYSTEM CONDITION - INCREMENTAL DATABASE UPDATE")
    progress(f"Run date      : {last_day} (Colombia time)")
    progress(f"Overlap       : {args.overlap_days} days")
    progress(f"XM delay      : {args.delay} seconds per request")
    progress(f"Daily datasets: {len(DATASETS)}")
    progress("=" * 72)
    LOG.info("XM update starting; request end %s; overlap %s days", last_day, args.overlap_days)
    with psycopg.connect(db_url, autocommit=True) as conn:
        ensure_log_table(conn)
        # Avoid database writes on an XM initialization failure.
        client = SimpleXMClient()
        cats = None
        try:
            cats = load_catalogs(client, last_day, args.delay, args.attempts)
            save_catalogs(conn, cats)
        except Exception:
            LOG.exception("Catalogues unavailable. Non-catalogue tables can still update.")
        failed = 0
        for table_index, table in enumerate(DATASETS, start=1):
            progress(f"\n{'=' * 72}")
            progress(f"[{table_index}/{len(DATASETS)}] {table}")
            progress("=" * 72)
            LOG.info("\n%s", "=" * 68)
            LOG.info("Updating %s", table)
            if cats is None and table in CATALOG_REQUIRED:
                max_day = latest_date(conn, table)
                start = min((max_day or last_day) - timedelta(days=args.overlap_days), last_day)
                result = dict(finished_at="", table_name=table, requested_start=start,
                              requested_end=last_day, status="FAILED", rows_received=0,
                              rows_inserted=0, rows_updated=0, dates_added="", dates_revised="",
                              message="XM catalogues unavailable; cannot safely classify resources")
            else:
                result = update_one(conn, client, table, cats, last_day,
                                    args.overlap_days, args.delay, args.attempts)
            result["finished_at"] = datetime.now(CO_TZ).isoformat(timespec="seconds")
            write_log(conn, result, args.log_file)
            progress(f"  RESULT       : {result['status']} | new={result['rows_inserted']} | "
                     f"revised={result['rows_updated']}")
            progress(f"  Dates added  : {result['dates_added'] or 'None'}")
            progress(f"  Message      : {result['message']}")
            LOG.info("%-30s %-11s inserted=%s updated=%s | %s", table, result["status"],
                     result["rows_inserted"], result["rows_updated"], result["message"])
            failed += result["status"] == "FAILED"
    progress(f"\n{'=' * 72}")
    progress(f"FINISHED | {len(DATASETS) - failed}/{len(DATASETS)} datasets without failure")
    progress(f"Log file: {args.log_file}")
    progress("=" * 72)
    LOG.info("Update finished: %s table(s) failed. Log: %s", failed, args.log_file)
    if failed:
        raise SystemExit(1)  # GitHub Actions can report the run as failed.


if __name__ == "__main__":
    main()
