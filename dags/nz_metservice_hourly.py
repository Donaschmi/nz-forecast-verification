"""Hourly MetService AWS observations (private; needs METSERVICE_API_KEY).

MetService's automatic weather stations at six of the seven airports report
every minute and measure rainfall in mm, which METAR cannot. The task keeps
only the top-of-hour records, whose 1-hour aggregates line up with the hourly
forecasts. Each run pulls the last 6 hours so a missed run is harmless.

The data is licensed for private use, so it stays in the local warehouse:
it is not dumped to the public raw-data release and no published mart reads
it. Without a key the task skips instead of failing.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow.sdk import dag, task
from common import DEFAULT_ARGS, RAW_METSERVICE


@dag(
    schedule="5 * * * *",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    dagrun_timeout=timedelta(minutes=30),
    tags=["ingest", "observations", "private"],
    doc_md=__doc__,
)
def nz_metservice_hourly():
    @task(outlets=[RAW_METSERVICE])
    def load_recent_metservice() -> int:
        from airflow.exceptions import AirflowSkipException

        from nzweather.tasks import MissingApiKey, ingest_recent_metservice

        try:
            return ingest_recent_metservice(hours=6)
        except MissingApiKey as exc:
            raise AirflowSkipException(str(exc)) from exc

    load_recent_metservice()


nz_metservice_hourly()
