"""Ingestion units of work.

Each function is one idempotent extract-and-load step. The Airflow DAGs call
these, and so does the CLI (``python -m nzweather``), so the pipeline can be
run and debugged without Airflow.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from nzweather import clients
from nzweather.config import MODELS, SNAPSHOT_HORIZON_HOURS, STATIONS
from nzweather.warehouse import connect, upsert

log = logging.getLogger(__name__)

STATION_IDS = [s.icao for s in STATIONS]


def ingest_recent_metar(hours: int = 6) -> int:
    """Load the last ``hours`` of METARs. Overlapping windows are harmless."""
    rows = clients.fetch_awc_metar(STATION_IDS, hours=hours)
    with connect() as con:
        return upsert(con, "raw.awc_metar", rows)


def ingest_metar_archive(start: date, end: date) -> int:
    """Load archived METARs for UTC dates [start, end)."""
    rows = clients.fetch_iem_asos(STATION_IDS, start, end)
    with connect() as con:
        return upsert(con, "raw.iem_asos", rows)


def ingest_forecast_snapshot(issued_at: datetime | None = None) -> int:
    """Store the forecast as served now, tagged with the hour it was taken."""
    now = datetime.now(UTC)
    issued_at = (issued_at or now).replace(minute=0, second=0, microsecond=0)
    rows = []
    for station in STATIONS:
        rows += clients.fetch_openmeteo_forecast(station, MODELS, issued_at, SNAPSHOT_HORIZON_HOURS)
    with connect() as con:
        return upsert(con, "raw.openmeteo_forecast_snapshots", rows)


def ingest_previous_runs(start: date, end: date) -> int:
    """Load forecasts of every lead day for valid dates [start, end] (inclusive)."""
    rows = []
    for station in STATIONS:
        # One request per model keeps URLs short and isolates a failing model.
        for model in MODELS:
            rows += clients.fetch_openmeteo_previous_runs(station, [model], start, end)
    with connect() as con:
        return upsert(con, "raw.openmeteo_previous_runs", rows)


def backfill(start: date, end: date, chunk_days: int = 14) -> None:
    """Historical load for [start, end): observations plus past forecasts."""
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + timedelta(days=chunk_days), end)
        log.info("backfilling %s -> %s", cursor, chunk_end)
        ingest_metar_archive(cursor, chunk_end)
        ingest_previous_runs(cursor, chunk_end - timedelta(days=1))
        cursor = chunk_end
