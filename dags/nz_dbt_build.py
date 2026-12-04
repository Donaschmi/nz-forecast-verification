"""Transform: run dbt whenever any raw table has new data.

Scheduled on Airflow assets rather than a cron, so it runs right after
ingestion and never against a half-loaded hour. ``dbt build`` runs models,
seeds, data tests and unit tests in dependency order; a failing test stops
downstream models from being built. Source freshness runs separately and
warns when an ingest DAG has silently stopped.

dbt lives in its own virtualenv inside the image (``/opt/dbt-venv``) so its
dependencies never conflict with Airflow's.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag
from common import (
    DEFAULT_ARGS,
    RAW_FORECAST_SNAPSHOTS,
    RAW_METAR,
    RAW_METAR_ARCHIVE,
    RAW_PREVIOUS_RUNS,
)

DBT = "/opt/dbt-venv/bin/dbt"
DBT_DIR = "/opt/airflow/dbt"
DBT_ENV = {
    "DBT_PROFILES_DIR": DBT_DIR,
    "DBT_TARGET_PATH": "/tmp/dbt-target",
    "DBT_LOG_PATH": "/tmp/dbt-logs",
    "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
}


@dag(
    schedule=(RAW_METAR | RAW_METAR_ARCHIVE | RAW_FORECAST_SNAPSHOTS | RAW_PREVIOUS_RUNS),
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args={**DEFAULT_ARGS, "retries": 1},
    dagrun_timeout=timedelta(minutes=30),
    tags=["transform", "dbt"],
    doc_md=__doc__,
)
def nz_dbt_build():
    build = BashOperator(
        task_id="dbt_build",
        bash_command=f"{DBT} build",
        cwd=DBT_DIR,
        env=DBT_ENV,
        append_env=True,
    )

    freshness = BashOperator(
        task_id="dbt_source_freshness",
        bash_command=f"{DBT} source freshness",
        cwd=DBT_DIR,
        env=DBT_ENV,
        append_env=True,
        trigger_rule="all_done",  # report staleness even if the build failed
    )

    build >> freshness


nz_dbt_build()
