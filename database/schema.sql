-- XM System Condition | CSV-compatible PostgreSQL schema
-- Run this DDL before importing CSVs. Dates are date-only (Colombia local observations).

CREATE TABLE IF NOT EXISTS catalog_resources (
    resource_code TEXT NOT NULL,
    resource_name TEXT,
    technology TEXT,
    energy_source TEXT,
    company_code TEXT,
    resource_type TEXT,
    PRIMARY KEY (resource_code)
);

CREATE TABLE IF NOT EXISTS catalog_reservoirs (
    reservoir_code TEXT NOT NULL,
    reservoir TEXT,
    region TEXT,
    PRIMARY KEY (reservoir_code)
);

CREATE TABLE IF NOT EXISTS demand_daily (
    date DATE NOT NULL,
    demand_gwh DOUBLE PRECISION,
    hours_observed INTEGER,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS demand_monthly (
    date DATE NOT NULL,
    demand_gwh DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS inflow_system_daily (
    date DATE NOT NULL,
    inflow_gwh DOUBLE PRECISION,
    historical_mean_gwh DOUBLE PRECISION,
    inflow_ratio DOUBLE PRECISION,
    reported_ratio DOUBLE PRECISION,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS inflow_system_monthly (
    date DATE NOT NULL,
    inflow_gwh DOUBLE PRECISION,
    historical_mean_gwh DOUBLE PRECISION,
    inflow_ratio DOUBLE PRECISION,
    reported_ratio DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS inflow_region_daily (
    date DATE NOT NULL,
    region TEXT NOT NULL,
    inflow_gwh DOUBLE PRECISION,
    historical_mean_gwh DOUBLE PRECISION,
    inflow_ratio DOUBLE PRECISION,
    PRIMARY KEY (date, region)
);

CREATE TABLE IF NOT EXISTS inflow_region_monthly (
    date DATE NOT NULL,
    region TEXT NOT NULL,
    inflow_gwh DOUBLE PRECISION,
    historical_mean_gwh DOUBLE PRECISION,
    inflow_ratio DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date, region)
);

CREATE TABLE IF NOT EXISTS inflow_relevant_daily (
    date DATE NOT NULL,
    river TEXT NOT NULL,
    inflow_gwh DOUBLE PRECISION,
    historical_mean_gwh DOUBLE PRECISION,
    inflow_ratio DOUBLE PRECISION,
    PRIMARY KEY (date, river)
);

CREATE TABLE IF NOT EXISTS inflow_relevant_monthly (
    date DATE NOT NULL,
    river TEXT NOT NULL,
    inflow_gwh DOUBLE PRECISION,
    historical_mean_gwh DOUBLE PRECISION,
    inflow_ratio DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date, river)
);

CREATE TABLE IF NOT EXISTS volume_system_daily (
    date DATE NOT NULL,
    system_ratio DOUBLE PRECISION,
    partial_volume_gwh DOUBLE PRECISION,
    partial_capacity_gwh DOUBLE PRECISION,
    partial_ratio DOUBLE PRECISION,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS volume_system_monthly (
    date DATE NOT NULL,
    as_of_date DATE,
    system_ratio DOUBLE PRECISION,
    partial_volume_gwh DOUBLE PRECISION,
    partial_capacity_gwh DOUBLE PRECISION,
    partial_ratio DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS volume_relevant_daily (
    date DATE NOT NULL,
    reservoir TEXT NOT NULL,
    reservoir_code TEXT,
    volume_ratio DOUBLE PRECISION,
    volume_gwh DOUBLE PRECISION,
    capacity_gwh DOUBLE PRECISION,
    PRIMARY KEY (date, reservoir)
);

CREATE TABLE IF NOT EXISTS volume_relevant_monthly (
    date DATE NOT NULL,
    as_of_date DATE,
    reservoir TEXT NOT NULL,
    reservoir_code TEXT,
    volume_ratio DOUBLE PRECISION,
    volume_gwh DOUBLE PRECISION,
    capacity_gwh DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date, reservoir)
);

CREATE TABLE IF NOT EXISTS volume_region_daily (
    date DATE NOT NULL,
    region TEXT NOT NULL,
    volume_gwh DOUBLE PRECISION,
    capacity_gwh DOUBLE PRECISION,
    volume_ratio DOUBLE PRECISION,
    PRIMARY KEY (date, region)
);

CREATE TABLE IF NOT EXISTS volume_region_monthly (
    date DATE NOT NULL,
    as_of_date DATE,
    region TEXT NOT NULL,
    volume_gwh DOUBLE PRECISION,
    capacity_gwh DOUBLE PRECISION,
    volume_ratio DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date, region)
);

CREATE TABLE IF NOT EXISTS spot_daily (
    date DATE NOT NULL,
    price_avg DOUBLE PRECISION,
    price_min DOUBLE PRECISION,
    price_max DOUBLE PRECISION,
    hours_observed INTEGER,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS spot_monthly (
    date DATE NOT NULL,
    price_avg DOUBLE PRECISION,
    price_min DOUBLE PRECISION,
    price_max DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS generation_technology_daily (
    date DATE NOT NULL,
    technology TEXT NOT NULL,
    generation_gwh DOUBLE PRECISION,
    PRIMARY KEY (date, technology)
);

CREATE TABLE IF NOT EXISTS generation_technology_monthly (
    date DATE NOT NULL,
    technology TEXT NOT NULL,
    generation_gwh DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date, technology)
);

CREATE TABLE IF NOT EXISTS generation_relevant_daily (
    date DATE NOT NULL,
    resource_code TEXT NOT NULL,
    generation_gwh DOUBLE PRECISION,
    PRIMARY KEY (date, resource_code)
);

CREATE TABLE IF NOT EXISTS generation_relevant_monthly (
    date DATE NOT NULL,
    resource_code TEXT NOT NULL,
    generation_gwh DOUBLE PRECISION,
    observation_days INTEGER,
    is_complete BOOLEAN,
    PRIMARY KEY (date, resource_code)
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id BIGSERIAL PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    error_message TEXT
);

-- Monthly tables use the FIRST day of a month as date.
-- is_complete=false for partial / missing-day months; do not present those as full-month totals.

-- One row per daily table per updater run. Same definition as ensure_log_table()
-- in ingestion/update_database.py; the API's /status endpoint reads it.
CREATE TABLE IF NOT EXISTS table_update_log (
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
);
