"""Shared Airflow objects for the NZ forecast verification DAGs."""

from __future__ import annotations

from datetime import timedelta

from airflow.sdk import Asset

# DuckDB allows a single writer process at a time. Every task that writes to
# the warehouse (ingestion and dbt) runs in this one-slot pool, so Airflow
# queues them instead of letting them fail on a file lock.
DUCKDB_POOL = "duckdb_writer"

# Assets let the dbt DAG run whenever any raw table changes, instead of on a
# clock that has to guess when ingestion finished.
RAW_METAR = Asset("duckdb://warehouse/raw/awc_metar")
RAW_METAR_ARCHIVE = Asset("duckdb://warehouse/raw/iem_asos")
RAW_FORECAST_SNAPSHOTS = Asset("duckdb://warehouse/raw/openmeteo_forecast_snapshots")
RAW_METSERVICE = Asset("duckdb://warehouse/raw/metservice_obs_hourly")
RAW_PREVIOUS_RUNS = Asset("duckdb://warehouse/raw/openmeteo_previous_runs")

DEFAULT_ARGS = {
    "owner": "nzweather",
    "retries": 3,
    "retry_delay": timedelta(minutes=5),
    "retry_exponential_backoff": True,
    "pool": DUCKDB_POOL,
}
