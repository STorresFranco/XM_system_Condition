"""XM System Condition | six-month CSV foundation for PostgreSQL.

Based on XM_System_Condition_Experimental_Clean.ipynb.

Run:
    pip install -r requirements.txt
    python backfill_xm.py
    python backfill_xm.py --as-of 2026-11-20

No database connection is necessary. The program creates CSV files and SQL DDL.
A successful window is cached as raw CSV so a VPN failure does not discard progress.
"""
from __future__ import annotations

import argparse
import calendar
import json
import logging
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import pydataxm
from pydataxm import *
import numpy as np
import pandas as pd
import requests

LOG = logging.getLogger("xm_backfill")
CO_TZ = timezone(timedelta(hours=-5))
KWH_PER_GWH = 1_000_000

# NOTE: XM's documented request cap is 30 days. Both endpoints are INCLUSIVE.
DEFAULT_CHUNK_DAYS = 30

# Existing business definitions copied from the experimental notebook.
RIVER_GROUPS = {
    "ANTIOQUIA": ["A. SAN LORENZO", "CARLOS LLERAS", "CONCEPCION", "DESV. EEPPM (NEC,PAJ,DOL)",
                  "ESCUELA DE MINAS", "GUADALUPE", "GUATAPE", "ITUANGO", "NARE CP", "PORCE III",
                  "PORCE2 CP", "SAN CARLOS", "SAN MIGUEL", "TENCHE"],
    "CENTRO": ["AMOYA", "BETANIA CP", "BOGOTA N.R.", "CUCUANA", "DESV. SAN MARCOS",
               "EL QUIMBO", "PRADO", "SOGAMOSO"],
    "ORIENTE": ["BATA", "CHUZA", "DESV. BATATAS", "DESV. CHIVOR", "GUAVIO"],
    "VALLE": ["ALTOANCHICAYA", "CALIMA", "DIGUA", "CAUCA SALVAJINA"],
    "CARIBE": ["SINU URRA"],
    "CALDAS": ["CAMPOALEGRE", "CHINCHINA", "DESV. MANSO", "ESTRELLA", "MIEL I",
               "SAN EUGENIO", "SAN FRANCISCO"],
}
RIVER_TO_REGION = {river: region for region, rivers in RIVER_GROUPS.items() for river in rivers}
assert len(RIVER_TO_REGION) == sum(map(len, RIVER_GROUPS.values()))

RELEVANT_RESERVOIRS = {"EL QUIMBO", "GUAVIO", "PENOL", "ESMERALDA", "TOPOCORO"}
# Names exactly as XM writes them, including the final dot in "BOGOTA N.R.".
RELEVANT_RIVERS = {"GUAVIO", "DESV. BATATAS", "DESV. CHIVOR", "EL QUIMBO",
                   "BOGOTA N.R.", "BATA", "NARE CP", "ITUANGO"}
# Calculated rivers, stored next to their parts: never add up all rivers of a date.
RIVER_TOTALS = {"TOTAL GUAVIO": {"GUAVIO", "DESV. BATATAS", "DESV. CHIVOR"}}
EXCLUDED_PARTIAL_RESERVOIR_CODES = {"AGREGADO", "MUNA", "TRONERAS"}
RELEVANT_COMPANY_CODE = "ENDG"
RELEVANT_EXTRA_RESOURCE_NAMES = {"CHIVOR", "SOGAMOSO", "GUATAPE", "ITUANGO"}
RELEVANT_EXCLUDED_RESOURCE_NAMES = {"SUBA", "SANTA ANA", "USAQUEN"}

# Historical requests (catalogues are one-day snapshots, fetched separately).
METRICS = [
    ("DemaReal", "Sistema"),
    ("PorcApor", "Sistema"),
    ("AporEner", "Sistema"),
    ("AporEner", "Rio"),
    ("AporEnerMediHist", "Sistema"),
    ("AporEnerMediHist", "Rio"),
    ("PorcVoluUtilDiar", "Sistema"),
    ("PorcVoluUtilDiar", "Embalse"),
    ("VoluUtilDiarEner", "Embalse"),
    ("CapaUtilDiarEner", "Embalse"),
    ("PrecBolsNaci", "Sistema"),
    ("Gene", "Recurso"),
]

# Table columns and composite keys must agree with the exported CSV and DDL.
# SQL type shorthand: date, text, float, integer, boolean.
SCHEMAS = {
    "catalog_resources": (["resource_code", "resource_name", "technology", "energy_source", "company_code", "resource_type"], ["resource_code"]),
    "catalog_reservoirs": (["reservoir_code", "reservoir", "region"], ["reservoir_code"]),
    "demand_daily": (["date", "demand_gwh", "hours_observed"], ["date"]),
    "demand_monthly": (["date", "demand_gwh", "observation_days", "is_complete"], ["date"]),
    "inflow_system_daily": (["date", "inflow_gwh", "historical_mean_gwh", "inflow_ratio", "reported_ratio"], ["date"]),
    "inflow_system_monthly": (["date", "inflow_gwh", "historical_mean_gwh", "inflow_ratio", "reported_ratio", "observation_days", "is_complete"], ["date"]),
    "inflow_region_daily": (["date", "region", "inflow_gwh", "historical_mean_gwh", "inflow_ratio"], ["date", "region"]),
    "inflow_region_monthly": (["date", "region", "inflow_gwh", "historical_mean_gwh", "inflow_ratio", "observation_days", "is_complete"], ["date", "region"]),
    "inflow_relevant_daily": (["date", "river", "inflow_gwh", "historical_mean_gwh", "inflow_ratio"], ["date", "river"]),
    "inflow_relevant_monthly": (["date", "river", "inflow_gwh", "historical_mean_gwh", "inflow_ratio", "observation_days", "is_complete"], ["date", "river"]),
    "volume_system_daily": (["date", "system_ratio", "partial_volume_gwh", "partial_capacity_gwh", "partial_ratio"], ["date"]),
    "volume_system_monthly": (["date", "as_of_date", "system_ratio", "partial_volume_gwh", "partial_capacity_gwh", "partial_ratio", "observation_days", "is_complete"], ["date"]),
    "volume_relevant_daily": (["date", "reservoir", "reservoir_code", "volume_ratio", "volume_gwh", "capacity_gwh"], ["date", "reservoir"]),
    "volume_relevant_monthly": (["date", "as_of_date", "reservoir", "reservoir_code", "volume_ratio", "volume_gwh", "capacity_gwh", "observation_days", "is_complete"], ["date", "reservoir"]),
    "volume_region_daily": (["date", "region", "volume_gwh", "capacity_gwh", "volume_ratio"], ["date", "region"]),
    "volume_region_monthly": (["date", "as_of_date", "region", "volume_gwh", "capacity_gwh", "volume_ratio", "observation_days", "is_complete"], ["date", "region"]),
    "spot_daily": (["date", "price_avg", "price_min", "price_max", "hours_observed"], ["date"]),
    "spot_monthly": (["date", "price_avg", "price_min", "price_max", "observation_days", "is_complete"], ["date"]),
    "generation_technology_daily": (["date", "technology", "generation_gwh"], ["date", "technology"]),
    "generation_technology_monthly": (["date", "technology", "generation_gwh", "observation_days", "is_complete"], ["date", "technology"]),
    "generation_relevant_daily": (["date", "resource_code", "generation_gwh"], ["date", "resource_code"]),
    "generation_relevant_monthly": (["date", "resource_code", "generation_gwh", "observation_days", "is_complete"], ["date", "resource_code"]),
}
CATALOG_TABLES = ["catalog_resources", "catalog_reservoirs"]
DAILY_TABLES = [n for n in SCHEMAS if n.endswith("_daily")]
MONTHLY_TABLES = [n for n in SCHEMAS if n.endswith("_monthly")]
assert len(DAILY_TABLES) == len(MONTHLY_TABLES) == 10

TEXT_FIELDS = {"region", "river", "reservoir", "reservoir_code", "resource_code", "resource_name",
               "technology", "energy_source", "company_code", "resource_type"}
DATE_FIELDS = {"date", "as_of_date"}
INT_FIELDS = {"hours_observed", "observation_days"}
BOOL_FIELDS = {"is_complete"}


def fetch_window_dates(start: date, end: date, chunk_days: int = DEFAULT_CHUNK_DAYS):
    """Produce *non-overlapping* inclusive windows, each at most 30 days."""
    if not (1 <= chunk_days <= 30):
        raise ValueError("chunk_days must be between 1 and 30 (inclusive)")
    if start > end:
        raise ValueError("start date cannot be after end date")
    left = start
    while left <= end:
        right = min(left + timedelta(days=chunk_days - 1), end)
        yield left, right
        left = right + timedelta(days=1)


def normal_date(value: str | date | datetime) -> date:
    return pd.Timestamp(value).date()


def display_period(today: date, start: date | None, end: date | None) -> tuple[date, date]:
    """Rolling 6 months ending yesterday, Colombia local time (unless overridden)."""
    last_day = end or (today - timedelta(days=1))
    first_day = start or (pd.Timestamp(last_day) - pd.DateOffset(months=6) + pd.Timedelta(days=1)).date()
    if first_day > last_day:
        raise ValueError("Invalid date range")
    return first_day, last_day


def normalize_id(series: pd.Series) -> pd.Series:
    """XM codes/names are typically uppercase; standardize joins and avoid whitespace mismatches."""
    return series.astype("string").str.strip().str.upper()


def fix_date_column(frame: pd.DataFrame, *, is_catalog: bool = False) -> pd.DataFrame:
    data = frame.copy()
    if "Date" not in data and not is_catalog:
        raise ValueError(f"XM returned no 'Date' field. Fields: {list(data.columns)}")
    # Some XM catalogue endpoints return a snapshot without a Date column.
    if "Date" in data:
        data["Date"] = pd.to_datetime(data["Date"], errors="raise").dt.normalize()
        if data["Date"].isna().any():
            raise ValueError("XM returned null dates")
    if "Values_Code" in data and "Values_code" not in data:
        data = data.rename(columns={"Values_Code": "Values_code"})
    for c in ["Name", "Values_code", "Values_Name", "Values_HydroRegion",
              "Values_Type", "Values_EnerSource", "Values_CompanyCode", "Values_RecType"]:
        if c in data:
            data[c] = normalize_id(data[c])
    return data


class SimpleXMClient:
    """Synchronous XM API client: one HTTP request at a time, no asyncio."""

    BASE_URL = "https://servapibi.xm.com.co"
    ENDPOINTS = {
        "HourlyEntities": ("hourly", "HourlyEntities"),
        "DailyEntities": ("daily", "DailyEntities"),
        "MonthlyEntities": ("monthly", "MonthlyEntities"),
        "AnnualEntities": ("annual", "AnnualEntities"),
        "ListsEntities": ("lists", "ListEntities"),
    }

    def __init__(self, timeout: int = 90):
        self.session = requests.Session()
        self.timeout = timeout
        # The metric catalogue tells us which endpoint each metric uses.
        response = self.session.post(
            f"{self.BASE_URL}/Lists",
            json={"MetricId": "ListadoMetricas"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        inventory = pd.json_normalize(response.json()["Items"], "ListEntities", "Date", sep="_")
        self.metric_types = {
            (str(row["Values_MetricId"]), str(row["Values_Entity"])): str(row["Values_Type"])
            for _, row in inventory.iterrows()
        }

    def request_data(self, metric: str, entity: str, start: date, end: date) -> pd.DataFrame:
        # This is deliberately one request for each <=30-day window.
        metric_type = self.metric_types.get((metric, entity))
        if metric_type is None:
            raise ValueError(f"Unknown XM metric/entity pair: {metric}/{entity}")
        endpoint, record_path = self.ENDPOINTS[metric_type]
        body = {"MetricId": metric, "Entity": entity}
        if endpoint != "lists":
            body.update({"StartDate": start.isoformat(), "EndDate": end.isoformat(), "Filter": []})
        response = self.session.post(
            f"{self.BASE_URL}/{endpoint}", json=body, timeout=self.timeout
        )
        response.raise_for_status()
        payload = response.json()
        if "Items" not in payload:
            raise ValueError(f"Unexpected XM response for {metric}/{entity}: no Items")
        return pd.json_normalize(payload["Items"], record_path, "Date", sep="_")


class XMReader:
    """API access with local per-window caching to survive interrupted VPN sessions."""

    def __init__(self, cache_dir: Path, *, refresh: bool, attempts: int, delay: float, client=None):
        self.cache_dir = cache_dir
        self.refresh = refresh
        self.attempts = attempts
        self.delay = delay
        if client is None:
            client = SimpleXMClient()
        self.client = client
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch(self, metric: str, entity: str, start: date, end: date) -> pd.DataFrame:
        filename = f"{metric}_{entity}_{start:%Y%m%d}_{end:%Y%m%d}.csv"
        cache_file = self.cache_dir / filename
        if cache_file.exists() and not self.refresh:
            LOG.info("CACHE  %-21s %-8s %s → %s", metric, entity, start, end)
            raw = pd.read_csv(cache_file, dtype="string", keep_default_na=False)
        else:
            raw = self._request(metric, entity, start, end)
            # Atomic file replacement: failed/disconnected writes cannot corrupt cached windows.
            temporary = cache_file.with_suffix(".tmp")
            raw.to_csv(temporary, index=False)
            temporary.replace(cache_file)
            LOG.info("XM     %-21s %-8s %s → %s (%s rows)", metric, entity, start, end, len(raw))
            if self.delay:
                time.sleep(self.delay)
        is_catalog = metric in {"ListadoRecursos", "ListadoEmbalses"}
        data = fix_date_column(raw, is_catalog=is_catalog)
        if data.empty:
            raise ValueError(f"No rows for {metric}/{entity} {start} → {end}")
        # Catalogues may be snapshots without dated rows, but notebook's catalogue requests include Date.
        if "Date" in data and not is_catalog:
            if not (data["Date"].between(pd.Timestamp(start), pd.Timestamp(end))).all():
                bad = data.loc[~data["Date"].between(pd.Timestamp(start), pd.Timestamp(end)), "Date"]
                raise ValueError(f"{metric}/{entity} returned out-of-range dates: {bad.head().tolist()}")
        return data

    def _request(self, metric: str, entity: str, start: date, end: date) -> pd.DataFrame:
        from requests.exceptions import RequestException, SSLError
        for attempt in range(1, self.attempts + 1):
            try:
                data = self.client.request_data(metric, entity, start, end)
                if not isinstance(data, pd.DataFrame) or data.empty:
                    raise ValueError(f"Empty/invalid XM response for {metric}/{entity}, {start} → {end}")
                return data
            except SSLError as exc:
                raise RuntimeError("SSL verification failed. Fix your VPN/corporate certificate; do not disable SSL.") from exc
            except (RequestException, ConnectionError, TimeoutError) as exc:
                if attempt == self.attempts:
                    raise RuntimeError(f"Connection failure: {metric}/{entity}, {start} → {end}") from exc
                pause = 2 ** (attempt - 1)
                LOG.warning("Retry %s/%s: %s/%s %s → %s; sleep %ss", attempt, self.attempts, metric, entity, start, end, pause)
                time.sleep(pause)
        raise AssertionError("Unreachable")

    def fetch_many(self, metric: str, entity: str, start: date, end: date, chunk_days: int) -> pd.DataFrame:
        frames = [self.fetch(metric, entity, a, b) for a, b in fetch_window_dates(start, end, chunk_days)]
        data = pd.concat(frames, ignore_index=True)
        key = ["Date"]
        if entity in ("Rio", "Embalse"):
            key.append("Name")
        elif entity == "Recurso":
            key.append("Values_code")
        if data.duplicated(key).any():
            example = data.loc[data.duplicated(key, keep=False), key].head(6).to_dict("records")
            raise ValueError(f"Duplicate observations for {metric}/{entity} on {key}: {example}")
        # An API can return fewer days than requested while appearing to succeed.
        observed = set(data["Date"].dt.date)
        expected = {start + timedelta(days=i) for i in range((end - start).days + 1)}
        missing = sorted(expected - observed)
        if missing:
            LOG.warning("%s/%s lacks %s / %s calendar dates; first: %s",
                        metric, entity, len(missing), len(expected), missing[:5])
        return data


def xm_values(df: pd.DataFrame, group_columns=(), *, gwh: bool = False) -> pd.DataFrame:
    keys = ["Date", *group_columns]
    result = df[keys + ["Value"]].copy()
    result["Value"] = pd.to_numeric(result["Value"], errors="coerce")
    if result["Value"].notna().sum() == 0:
        raise ValueError("XM Value column has no numeric data; inspect the response format")
    if result["Value"].isna().any():
        LOG.warning("%s of %s Value observations are missing/non-numeric", int(result["Value"].isna().sum()), len(result))
    if gwh:
        result["Value"] /= KWH_PER_GWH
    return result


def xm_hours(frame: pd.DataFrame) -> pd.DataFrame:
    columns = sorted(c for c in frame.columns if c.startswith("Values_Hour"))
    if not columns:
        raise ValueError("No 'Values_Hour...' columns: hourly shape unexpected")
    if len(columns) != 24:
        LOG.warning("Hourly response has %s hourly columns (expected 24)", len(columns))
    values = frame[columns].apply(pd.to_numeric, errors="coerce")
    missing_rows = values.notna().sum(axis=1).eq(0).sum()
    if missing_rows:
        raise ValueError(f"{missing_rows} XM observations have no valid numeric hourly values")
    if values.notna().sum(axis=1).lt(24).any():
        LOG.warning("At least one hourly record contains fewer than 24 values")
    return values


def ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    return numerator / denominator.replace(0, np.nan)


def month_start(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series).dt.to_period("M").dt.to_timestamp()


def coverage(daily: pd.DataFrame, groups: list[str], start: date, end: date) -> pd.DataFrame:
    """Monthly completeness is based on observed dates, NOT on a successful API response.

    A partial first/last calendar month stays flagged as incomplete. Each group gets
    its own observation_days and is_complete (do not infer missing plant generation = 0).
    """
    input_data = daily[["date", *groups]].copy()
    input_data["date"] = month_start(input_data["date"])
    output = (input_data.groupby(["date", *groups], dropna=False, as_index=False)
                         .size().rename(columns={"size": "observation_days"}))
    days_in_month = output["date"].dt.days_in_month
    month_ends = output["date"] + pd.offsets.MonthEnd(1)
    full_in_window = ((output["date"].dt.date >= start) & (month_ends.dt.date <= end))
    output["is_complete"] = full_in_window & output["observation_days"].eq(days_in_month)
    return output


def monthly_sum(daily: pd.DataFrame, groups: list[str], value_fields: list[str], start: date, end: date) -> pd.DataFrame:
    data = daily.copy()
    data["date"] = month_start(data["date"])
    grouped = data.groupby(["date", *groups], dropna=False, as_index=False)[value_fields].sum(min_count=1)
    result = grouped.merge(coverage(daily, groups, start, end), on=["date", *groups], validate="one_to_one")
    return result


def monthly_latest(daily: pd.DataFrame, groups: list[str], start: date, end: date) -> pd.DataFrame:
    """Month-end *snapshot*, not average or sum, with exact AsOf date."""
    frame = daily.sort_values("date").copy()
    frame["month"] = month_start(frame["date"])
    latest = frame.groupby(["month", *groups], dropna=False).tail(1).copy()
    latest.insert(1, "as_of_date", latest["date"])
    latest["date"] = latest.pop("month")
    return latest.merge(coverage(daily, groups, start, end), on=["date", *groups], validate="one_to_one")


def build_catalogs(resources: pd.DataFrame, reservoirs: pd.DataFrame) -> dict[str, pd.DataFrame]:
    resources = resources.copy()
    reservoirs = reservoirs.copy()
    cat_resource_cols = {
        "Values_code": "resource_code", "Values_Name": "resource_name", "Values_Type": "technology",
        "Values_EnerSource": "energy_source", "Values_CompanyCode": "company_code", "Values_RecType": "resource_type",
    }
    cat_reservoir_cols = {
        "Values_code": "reservoir_code", "Values_Name": "reservoir", "Values_HydroRegion": "region"
    }
    c1 = resources[list(cat_resource_cols)].rename(columns=cat_resource_cols)
    c2 = reservoirs[list(cat_reservoir_cols)].rename(columns=cat_reservoir_cols)
    for frame, key in ((c1, "resource_code"), (c2, "reservoir_code")):
        before = len(frame)
        frame.drop_duplicates(inplace=True)
        if frame.duplicated(key).any():
            LOG.warning("Catalog has conflicting records for %s; keeping last snapshot row", key)
            frame.drop_duplicates(key, keep="last", inplace=True)
        if (frame[key].isna() | frame[key].eq("")).any():
            raise ValueError(f"Null catalogue ID in {key}")
        LOG.info("Catalogue %-16s %s unique rows (from %s)", key, len(frame), before)
    if c2.duplicated("reservoir").any():
        raise ValueError("Multiple reservoir codes map to the same Name; cannot safely join by Name")
    return {"catalog_resources": c1.reset_index(drop=True),
            "catalog_reservoirs": c2.reset_index(drop=True)}


def build_daily(raw: dict[tuple[str, str], pd.DataFrame], cats: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Metric transformations follow the original exploratory notebook."""
    output: dict[str, pd.DataFrame] = {}

    # 1. DEMAND: daily sum of 24 kWh observations, expressed in GWh.
    demand_raw = raw[("DemaReal", "Sistema")]
    demand_hours = xm_hours(demand_raw)
    output["demand_daily"] = pd.DataFrame({
        "date": demand_raw["Date"], "demand_gwh": demand_hours.sum(axis=1, min_count=1) / KWH_PER_GWH,
        "hours_observed": demand_hours.notna().sum(axis=1),
    })

    # 2. SYSTEM / REGIONAL INFLOWS: actual and historical kWh → GWh.
    actual_sys = xm_values(raw[("AporEner", "Sistema")], gwh=True).rename(columns={"Value": "inflow_gwh", "Date": "date"})
    mean_sys = xm_values(raw[("AporEnerMediHist", "Sistema")], gwh=True).rename(columns={"Value": "historical_mean_gwh", "Date": "date"})
    reported = xm_values(raw[("PorcApor", "Sistema")]).rename(columns={"Value": "reported_ratio", "Date": "date"})
    inflow_sys = (actual_sys.merge(mean_sys, on="date", validate="one_to_one")
                            .merge(reported, on="date", how="left", validate="one_to_one"))
    inflow_sys["inflow_ratio"] = ratio(inflow_sys["inflow_gwh"], inflow_sys["historical_mean_gwh"])
    output["inflow_system_daily"] = inflow_sys

    def per_region(metric: str) -> pd.DataFrame:
        river = xm_values(raw[(metric, "Rio")], ["Name"], gwh=True)
        river["region"] = river["Name"].map(RIVER_TO_REGION)
        missing = sorted(set(river["Name"].dropna()) - set(RIVER_TO_REGION))
        if missing:
            LOG.warning("%s: %s rivers excluded by your explicit region mapping: %s", metric, len(missing), missing)
        return (river.dropna(subset=["region"]).rename(columns={"Date": "date"})
                     .groupby(["date", "region"], as_index=False)["Value"].sum(min_count=1))

    inflow_region = per_region("AporEner").rename(columns={"Value": "inflow_gwh"}).merge(
        per_region("AporEnerMediHist").rename(columns={"Value": "historical_mean_gwh"}),
        on=["date", "region"], validate="one_to_one")
    inflow_region["inflow_ratio"] = ratio(inflow_region["inflow_gwh"], inflow_region["historical_mean_gwh"])
    output["inflow_region_daily"] = inflow_region
    output["inflow_relevant_daily"] = relevant_inflows(raw[("AporEner", "Rio")], raw[("AporEnerMediHist", "Rio")])

    # 3. RESERVOIR VOLUMES: preserve actual stored energy and useful capacity.
    system_ratio = xm_values(raw[("PorcVoluUtilDiar", "Sistema")]).rename(
        columns={"Date": "date", "Value": "system_ratio"})
    reservoir_ratio = xm_values(raw[("PorcVoluUtilDiar", "Embalse")], ["Name"]).rename(
        columns={"Date": "date", "Name": "reservoir", "Value": "volume_ratio"})
    volume = xm_values(raw[("VoluUtilDiarEner", "Embalse")], ["Name"], gwh=True).rename(
        columns={"Date": "date", "Name": "reservoir", "Value": "volume_gwh"})
    capacity = xm_values(raw[("CapaUtilDiarEner", "Embalse")], ["Name"], gwh=True).rename(
        columns={"Date": "date", "Name": "reservoir", "Value": "capacity_gwh"})
    balance = volume.merge(capacity, on=["date", "reservoir"], validate="one_to_one")
    res_catalog = cats["catalog_reservoirs"]

    # Explicitly preserve the notebook's partial-system exclusion rule by *code*.
    partial_catalog = res_catalog.loc[~res_catalog["reservoir_code"].isin(EXCLUDED_PARTIAL_RESERVOIR_CODES)]
    partial_balance = balance.loc[balance["reservoir"].isin(partial_catalog["reservoir"])]
    partial = (partial_balance.groupby("date", as_index=False)[["volume_gwh", "capacity_gwh"]]
                              .sum(min_count=1).rename(columns={"volume_gwh": "partial_volume_gwh",
                                                                "capacity_gwh": "partial_capacity_gwh"}))
    partial["partial_ratio"] = ratio(partial["partial_volume_gwh"], partial["partial_capacity_gwh"])
    output["volume_system_daily"] = system_ratio.merge(partial, on="date", how="left", validate="one_to_one")

    # Relevant reservoir reported XM percentage + energy and capacity, all keyed by date/name.
    selected = reservoir_ratio.loc[reservoir_ratio["reservoir"].isin(RELEVANT_RESERVOIRS)]
    output["volume_relevant_daily"] = (selected.merge(balance, on=["date", "reservoir"], how="left", validate="one_to_one")
              .merge(res_catalog[["reservoir", "reservoir_code"]], on="reservoir", how="left", validate="many_to_one"))
    missing_relevant = RELEVANT_RESERVOIRS - set(output["volume_relevant_daily"]["reservoir"])
    if missing_relevant:
        LOG.warning("No reported volume for these relevant reservoirs: %s", sorted(missing_relevant))

    unmapped = set(balance["reservoir"]) - set(res_catalog["reservoir"])
    if unmapped:
        LOG.warning("Volume observations excluded from regional totals (no reservoir catalogue match): %s", sorted(unmapped))
    regional_balance = balance.merge(res_catalog[["reservoir", "region"]], on="reservoir", how="inner", validate="many_to_one")
    volume_region = regional_balance.groupby(["date", "region"], as_index=False)[["volume_gwh", "capacity_gwh"]].sum(min_count=1)
    volume_region["volume_ratio"] = ratio(volume_region["volume_gwh"], volume_region["capacity_gwh"])
    output["volume_region_daily"] = volume_region

    # 4. SPOT: daily mean/min/max over 24 COP/kWh hourly values.
    spot_raw = raw[("PrecBolsNaci", "Sistema")]
    spot_hours = xm_hours(spot_raw)
    output["spot_daily"] = pd.DataFrame({
        "date": spot_raw["Date"], "price_avg": spot_hours.mean(axis=1),
        "price_min": spot_hours.min(axis=1), "price_max": spot_hours.max(axis=1),
        "hours_observed": spot_hours.notna().sum(axis=1),
    })

    # 5. GENERATION: group by XM's Technology (Values_Type), NOT by fuel source.
    # The catalogue also retains EnergySource so a fuel breakdown can be added later.
    gene = raw[("Gene", "Recurso")]
    generation_hours = xm_hours(gene)
    generation = pd.DataFrame({
        "date": gene["Date"], "resource_code": gene["Values_code"],
        "generation_gwh": generation_hours.sum(axis=1, min_count=1) / KWH_PER_GWH,
    })
    enriched = generation.merge(cats["catalog_resources"], on="resource_code", how="left", validate="many_to_one")
    no_metadata = enriched.loc[enriched["resource_name"].isna(), "resource_code"].unique().tolist()
    if no_metadata:
        LOG.warning("Generation records missing catalogue mapping: %s", no_metadata[:30])
    # Unknown resources are visible as 'UNKNOWN' rather than silently excluded from totals.
    enriched["technology"] = enriched["technology"].fillna("UNKNOWN")
    output["generation_technology_daily"] = enriched.groupby(["date", "technology"], as_index=False)["generation_gwh"].sum(min_count=1)
    chosen = ((enriched["company_code"].eq(RELEVANT_COMPANY_CODE)
              & ~enriched["resource_type"].eq("AUTOGENERADOR")
              & ~enriched["resource_name"].isin(RELEVANT_EXCLUDED_RESOURCE_NAMES))
              | enriched["resource_name"].isin(RELEVANT_EXTRA_RESOURCE_NAMES))
    output["generation_relevant_daily"] = enriched.loc[chosen, ["date", "resource_code", "generation_gwh"]]
    return output


def relevant_inflows(actual: pd.DataFrame, mean: pd.DataFrame) -> pd.DataFrame:
    """Daily inflow of each relevant river, plus the calculated RIVER_TOTALS.

    XM omits rivers with zero inflow instead of reporting 0: its system total
    equals the sum of the rivers it does list. So a river missing on a date XM
    has published, but present in the historical means, is stored as 0.
    """
    measures = ["inflow_gwh", "historical_mean_gwh"]

    def per_river(source: pd.DataFrame, measure: str) -> pd.DataFrame:
        rivers = xm_values(source, ["Name"], gwh=True).rename(
            columns={"Date": "date", "Name": "river", "Value": measure})
        missing = RELEVANT_RIVERS - set(rivers["river"])
        if missing:
            LOG.warning("XM reported no %s for these relevant rivers: %s", measure, sorted(missing))
        return rivers.loc[rivers["river"].isin(RELEVANT_RIVERS), ["date", "river", measure]]

    result = per_river(mean, measures[1]).merge(
        per_river(actual, measures[0]), on=["date", "river"], how="left", validate="one_to_one", indicator="source")
    result.loc[result["source"].eq("left_only"), "inflow_gwh"] = 0.0
    result = result.loc[result["date"].isin(actual["Date"])].drop(columns="source")
    totals = []
    for name, parts in RIVER_TOTALS.items():
        rows = result.loc[result["river"].isin(parts)].dropna(subset=measures)
        # A day missing any part gets no total: a partial sum would look like a real drop.
        rows = rows.loc[rows.groupby("date")["river"].transform("size").eq(len(parts))]
        totals.append(rows.groupby("date", as_index=False)[measures].sum().assign(river=name))
    result = pd.concat([result, *(t for t in totals if not t.empty)], ignore_index=True)
    result["inflow_ratio"] = ratio(result["inflow_gwh"], result["historical_mean_gwh"])
    return result


def build_monthly(daily: dict[str, pd.DataFrame], start: date, end: date) -> dict[str, pd.DataFrame]:
    output: dict[str, pd.DataFrame] = {}

    output["demand_monthly"] = monthly_sum(daily["demand_daily"], [], ["demand_gwh"], start, end)
    # An otherwise full month with an incomplete hourly day must not be labeled complete.
    bad_demand = (daily["demand_daily"].loc[daily["demand_daily"]["hours_observed"] != 24, "date"]
                  .dt.to_period("M").dt.to_timestamp().unique())
    output["demand_monthly"].loc[output["demand_monthly"]["date"].isin(bad_demand), "is_complete"] = False

    for kind in ("system", "region", "relevant"):
        table = f"inflow_{kind}_daily"
        groups = ["region"] if kind == "region" else ["river"] if kind == "relevant" else []
        frame = monthly_sum(daily[table], groups, ["inflow_gwh", "historical_mean_gwh"], start, end)
        frame["inflow_ratio"] = ratio(frame["inflow_gwh"], frame["historical_mean_gwh"])
        if kind == "system":
            # Notebook's monthly reported ratio = mean of daily PorcApor values.
            reported = daily[table].assign(date=month_start(daily[table]["date"]))
            reported = reported.groupby("date", as_index=False)["reported_ratio"].mean()
            frame = frame.merge(reported, on="date", how="left", validate="one_to_one")
        output[f"inflow_{kind}_monthly"] = frame

    for kind in ("system", "relevant", "region"):
        groups = ["reservoir"] if kind == "relevant" else ["region"] if kind == "region" else []
        output[f"volume_{kind}_monthly"] = monthly_latest(daily[f"volume_{kind}_daily"], groups, start, end)

    prices = daily["spot_daily"].copy()
    prices["date"] = month_start(prices["date"])
    frame = prices.groupby("date", as_index=False).agg(
        price_avg=("price_avg", "mean"), price_min=("price_min", "min"), price_max=("price_max", "max"))
    output["spot_monthly"] = frame.merge(coverage(daily["spot_daily"], [], start, end), on="date", validate="one_to_one")
    bad_spot = (daily["spot_daily"].loc[daily["spot_daily"]["hours_observed"] != 24, "date"]
                .dt.to_period("M").dt.to_timestamp().unique())
    output["spot_monthly"].loc[output["spot_monthly"]["date"].isin(bad_spot), "is_complete"] = False

    output["generation_technology_monthly"] = monthly_sum(
        daily["generation_technology_daily"], ["technology"], ["generation_gwh"], start, end)
    output["generation_relevant_monthly"] = monthly_sum(
        daily["generation_relevant_daily"], ["resource_code"], ["generation_gwh"], start, end)
    return output


def type_of_column(col: str) -> str:
    if col in DATE_FIELDS:
        return "DATE"
    if col in TEXT_FIELDS:
        return "TEXT"
    if col in INT_FIELDS:
        return "INTEGER"
    if col in BOOL_FIELDS:
        return "BOOLEAN"
    return "DOUBLE PRECISION"


def create_schema_sql(path: Path) -> None:
    """DDL is generated from the SAME schemas used to validate the CSV exports."""
    definitions = ["-- XM System Condition | CSV-compatible PostgreSQL schema",
                   "-- Run this DDL before importing CSVs. Dates are date-only (Colombia local observations).", ""]
    for table, (fields, key) in SCHEMAS.items():
        lines = []
        for col in fields:
            suffix = " NOT NULL" if col in key else ""
            lines.append(f"    {col} {type_of_column(col)}{suffix}")
        lines.append(f"    PRIMARY KEY ({', '.join(key)})")
        definitions.append(f"CREATE TABLE IF NOT EXISTS {table} (\n" + ",\n".join(lines) + "\n);\n")
    # Operational table: created empty; populated by the future scheduled updater.
    definitions.append("""CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id BIGSERIAL PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    error_message TEXT
);\n""")
    definitions.append("-- Monthly tables use the FIRST day of a month as date.")
    definitions.append("-- is_complete=false for partial / missing-day months; do not present those as full-month totals.")
    path.write_text("\n".join(definitions) + "\n", encoding="utf-8")


def validate_and_export(tables: dict[str, pd.DataFrame], root: Path, start: date, end: date) -> dict[str, Any]:
    tables_dir = root / "csv"
    tables_dir.mkdir(parents=True, exist_ok=True)
    inventory: dict[str, Any] = {}
    for table, (fields, keys) in SCHEMAS.items():
        if table not in tables:
            raise KeyError(f"Missing table {table}")
        frame = tables[table].copy()
        extra = set(frame) - set(fields)
        missing = set(fields) - set(frame)
        if extra or missing:
            raise ValueError(f"{table} columns mismatch: extra={extra}, missing={missing}")
        frame = frame[fields].copy()
        if frame.empty:
            raise ValueError(f"{table} has no observations. Refusing to export an incomplete foundation")
        for column in DATE_FIELDS & set(frame.columns):
            frame[column] = pd.to_datetime(frame[column]).dt.strftime("%Y-%m-%d")
        if frame[keys].isna().any().any():
            raise ValueError(f"{table} contains null primary keys")
        if frame.duplicated(keys).any():
            raise ValueError(f"{table} contains duplicate keys {keys}")
        frame = frame.sort_values(keys).reset_index(drop=True)
        filepath = tables_dir / f"{table}.csv"
        frame.to_csv(filepath, index=False, float_format="%.10g")
        dates = pd.to_datetime(frame["date"]) if "date" in frame else None
        incomplete = int((~frame["is_complete"].astype(bool)).sum()) if "is_complete" in frame else None
        inventory[table] = {
            "rows": len(frame), "first_date": str(dates.min().date()) if dates is not None else None,
            "last_date": str(dates.max().date()) if dates is not None else None,
            "incomplete_month_records": incomplete, "filename": f"csv/{table}.csv",
        }
        LOG.info("EXPORT %-30s %7s rows", table, len(frame))
    create_schema_sql(root / "schema.sql")
    return inventory


def run(reader: XMReader, start: date, end: date, *, chunk_days: int, output_dir: Path) -> dict[str, Any]:
    raw = {}
    for metric, entity in METRICS:
        raw[(metric, entity)] = reader.fetch_many(metric, entity, start, end, chunk_days)

    # Catalogue metadata is a snapshot at end_date, consistent with the notebook.
    cats = build_catalogs(
        reader.fetch("ListadoRecursos", "Sistema", end, end),
        reader.fetch("ListadoEmbalses", "Sistema", end, end),
    )
    daily = build_daily(raw, cats)
    monthly = build_monthly(daily, start, end)
    tables = {**cats, **daily, **monthly}
    inventory = validate_and_export(tables, output_dir, start, end)
    manifest = {
        "data_source": "XM (synchronous requests)",
        "generated_at_colombia": datetime.now(CO_TZ).isoformat(timespec="seconds"),
        "start_date": str(start), "end_date": str(end),
        "api_max_days_inclusive": chunk_days,
        "units": {"energy": "GWh", "spot_price": "COP/kWh", "ratios": "fraction, 1.0 = 100%"},
        "monthly_rules": {"energy": "sum", "spot_mean": "mean of daily means",
                          "volume": "last available observation within each calendar month",
                          "monthly_date": "first day of calendar month"},
        "generation_grouping": "XM Values_Type (Technology), not Values_EnerSource (fuel/source)",
        "tables": inventory,
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def cli(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--as-of", type=date.fromisoformat, help="Override today's Colombia date (YYYY-MM-DD)")
    p.add_argument("--start-date", type=date.fromisoformat, help="Override historical start date")
    p.add_argument("--end-date", type=date.fromisoformat, help="Override historical end date")
    p.add_argument("--chunk-days", type=int, default=DEFAULT_CHUNK_DAYS, help="Max inclusive API days (1-30)")
    p.add_argument("--output-dir", type=Path, default=Path("data") / "foundation")
    p.add_argument("--refresh-cache", action="store_true", help="Refetch all windows even if cached locally")
    p.add_argument("--attempts", type=int, default=3)
    p.add_argument("--delay", type=float, default=1.5, help="Seconds between fresh API requests")
    return p.parse_args(argv)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    args = cli(argv)
    if args.attempts < 1 or args.delay < 0:
        raise ValueError("attempts must be >=1 and delay >=0")
    first, last = display_period(args.as_of or datetime.now(CO_TZ).date(), args.start_date, args.end_date)
    output_dir = args.output_dir.resolve()
    LOG.info("Building XM foundation: %s → %s (inclusive), in up-to-%s-day windows", first, last, args.chunk_days)
    LOG.info("Output: %s", output_dir)
    reader = XMReader(output_dir / "raw_cache", refresh=args.refresh_cache,
                      attempts=args.attempts, delay=args.delay)
    try:
        manifest = run(reader, first, last, chunk_days=args.chunk_days, output_dir=output_dir)
    except Exception:
        LOG.exception("Backfill FAILED; completed raw windows remain cached. Fix the issue and rerun.")
        raise
    incomplete = sum(x.get("incomplete_month_records") or 0 for x in manifest["tables"].values())
    LOG.info("SUCCESS: %s CSV tables, %s incomplete monthly rows (partial months included).",
             len(manifest["tables"]), incomplete)
    LOG.info("SQL DDL: %s | Manifest: %s", output_dir / "schema.sql", output_dir / "manifest.json")


if __name__ == "__main__":
    main()
