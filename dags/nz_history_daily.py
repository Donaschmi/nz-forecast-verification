"""Daily load of the finished UTC day: archived METARs and past forecasts.

Each run owns exactly one UTC date (the day before its logical date), so the
DAG is a textbook partitioned backfill: with ``catchup=True`` the scheduler
fills history from ``start_date``, and any range can be (re)loaded with

    airflow backfill create --dag-id nz_history_daily \\
        --from-date 2026-09-01 --to-date 2026-10-01 --reprocess-behavior completed

Both loads are idempotent upserts, so reprocessing a day is always safe.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow.sdk import dag, get_current_context, task
from common import DEFAULT_ARGS, RAW_METAR_ARCHIVE, RAW_PREVIOUS_RUNS


def _target_date():
    """The UTC date this run is responsible for."""
    logical_date = get_current_context()["logical_date"]
    return (logical_date - timedelta(days=1)).date()


@dag(
    # 02:00 UTC: the previous UTC day is complete and the archive has caught up.
    schedule="0 2 * * *",
    start_date=datetime(2026, 9, 2),  # first run loads 1 September
    catchup=True,
    max_active_runs=2,
    default_args=DEFAULT_ARGS,
    dagrun_timeout=timedelta(hours=1),
    tags=["ingest", "backfill"],
    doc_md=__doc__,
)
def nz_history_daily():
    @task(outlets=[RAW_METAR_ARCHIVE])
    def load_metar_archive() -> int:
        from nzweather.tasks import ingest_metar_archive

        day = _target_date()
        return ingest_metar_archive(day, day + timedelta(days=1))

    @task(outlets=[RAW_PREVIOUS_RUNS])
    def load_previous_runs() -> int:
        from nzweather.tasks import ingest_previous_runs

        day = _target_date()
        return ingest_previous_runs(day, day)

    load_metar_archive() >> load_previous_runs()


nz_history_daily()
