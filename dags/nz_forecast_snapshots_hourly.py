"""Hourly snapshot of the live Open-Meteo forecast for every station and model.

This is the only way to measure short lead times (1h, 3h, 6h...): the
previous-runs API only goes in 24-hour steps. Snapshots cannot be backfilled,
so a run that does not happen leaves a gap. That is why the task records the
hour it actually ran, not the run's logical date: a late or re-run task must
not pretend it saw the forecast earlier than it did.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow.sdk import dag, task
from common import DEFAULT_ARGS, RAW_FORECAST_SNAPSHOTS


@dag(
    schedule="5 * * * *",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args={**DEFAULT_ARGS, "retries": 2, "retry_delay": timedelta(minutes=2)},
    dagrun_timeout=timedelta(minutes=30),
    tags=["ingest", "forecasts"],
    doc_md=__doc__,
)
def nz_forecast_snapshots_hourly():
    @task(outlets=[RAW_FORECAST_SNAPSHOTS])
    def snapshot_forecasts() -> int:
        from nzweather.tasks import ingest_forecast_snapshot

        return ingest_forecast_snapshot()

    snapshot_forecasts()


nz_forecast_snapshots_hourly()
