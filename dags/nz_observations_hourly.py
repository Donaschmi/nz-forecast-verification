"""Hourly METAR ingest from aviationweather.gov.

aviationweather.gov only keeps about 8 days of reports, so this DAG is what
builds a continuous observation history going forward. Each run pulls the
last 6 hours: the overlap makes a missed or failed run harmless, and the
idempotent upsert absorbs the duplicates.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow.sdk import dag, task
from common import DEFAULT_ARGS, RAW_METAR


@dag(
    schedule="10 * * * *",  # NZ airports report on the hour; give feeds 10 min to publish
    start_date=datetime(2026, 12, 1),
    catchup=False,  # the API only serves "the last N hours", so old runs add nothing
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    dagrun_timeout=timedelta(minutes=30),
    tags=["ingest", "observations"],
    doc_md=__doc__,
)
def nz_observations_hourly():
    @task(outlets=[RAW_METAR])
    def load_recent_metar() -> int:
        from nzweather.tasks import ingest_recent_metar

        return ingest_recent_metar(hours=6)

    load_recent_metar()


nz_observations_hourly()
