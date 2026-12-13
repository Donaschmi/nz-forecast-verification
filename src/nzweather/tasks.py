"""Ingestion units of work.

Each function is one idempotent extract-and-load step. The Airflow DAGs call
these, and so does the CLI (``python -m nzweather``), so the pipeline can be
run and debugged without Airflow.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta

import requests

from nzweather import clients
from nzweather.config import (
    METSERVICE_STATION_IDS,
    MODELS,
    SNAPSHOT_HORIZON_HOURS,
    STATIONS,
    metservice_api_base,
    metservice_api_key,
)
from nzweather.warehouse import connect, upsert

log = logging.getLogger(__name__)

STATION_IDS = [s.icao for s in STATIONS]

# aviationweather.gov keeps about this much METAR history.
AWC_HISTORY_DAYS = 7


def ingest_recent_metar(hours: int = 6) -> int:
    """Load the last ``hours`` of METARs. Overlapping windows are harmless."""
    rows = clients.fetch_awc_metar(STATION_IDS, hours=hours)
    with connect() as con:
        return upsert(con, "raw.awc_metar", rows)


def _stations(only: Iterable[str] | None):
    return [s for s in STATIONS if only is None or s.icao in set(only)]


def ingest_metar_archive(start: date, end: date, only: Iterable[str] | None = None) -> int:
    """Load archived METARs for UTC dates [start, end)."""
    rows = clients.fetch_iem_asos([s.icao for s in _stations(only)], start, end)
    with connect() as con:
        return upsert(con, "raw.iem_asos", rows)


class MissingApiKey(RuntimeError):
    pass


def ingest_metservice(start: datetime, end: datetime, only: Iterable[str] | None = None) -> int:
    """Load hourly MetService observations for [start, end] (UTC).

    The API serves at most one day per request and about 30 requests a
    minute, so this walks one day at a time and paces itself.
    """
    api_key = metservice_api_key()
    if not api_key:
        raise MissingApiKey("set METSERVICE_API_KEY to load MetService observations")
    base_url = metservice_api_base()
    start, end = (clients._utc_naive(t) for t in (start, end))

    loaded = 0
    for station in _stations(only):
        ms_id = METSERVICE_STATION_IDS.get(station.icao)
        if ms_id is None:
            continue
        rows = []
        cursor = start
        while cursor < end:
            # The API accepts windows of up to one day.
            chunk_end = min(cursor + timedelta(days=1), end)
            rows += clients.fetch_metservice_observations(
                station.icao, ms_id, cursor, chunk_end, api_key, base_url
            )
            time.sleep(clients.METSERVICE_MIN_INTERVAL_S)
            cursor = chunk_end
        # One load per station, so a failure late in a long backfill keeps
        # the stations already fetched.
        with connect() as con:
            loaded += upsert(con, "raw.metservice_obs_hourly", rows)
    return loaded


def ingest_recent_metservice(hours: int = 6) -> int:
    """Load the last ``hours`` of MetService observations."""
    end = datetime.now(UTC).replace(second=0, microsecond=0)
    return ingest_metservice(end - timedelta(hours=hours), end)


def ingest_forecast_snapshot(issued_at: datetime | None = None) -> int:
    """Store the forecast as served now, tagged with the hour it was taken."""
    now = datetime.now(UTC)
    issued_at = (issued_at or now).replace(minute=0, second=0, microsecond=0)
    rows = []
    for station in STATIONS:
        rows += clients.fetch_openmeteo_forecast(station, MODELS, issued_at, SNAPSHOT_HORIZON_HOURS)
    with connect() as con:
        return upsert(con, "raw.openmeteo_forecast_snapshots", rows)


def ingest_previous_runs(start: date, end: date, only: Iterable[str] | None = None) -> int:
    """Load forecasts of every lead day for valid dates [start, end] (inclusive)."""
    rows = []
    for station in _stations(only):
        # One request per model keeps URLs short and isolates a failing model.
        for model in MODELS:
            rows += clients.fetch_openmeteo_previous_runs(station, [model], start, end)
    with connect() as con:
        return upsert(con, "raw.openmeteo_previous_runs", rows)


def backfill(start: date, end: date, chunk_days: int = 7, only: Iterable[str] | None = None) -> None:
    """Historical load for [start, end): observations plus past forecasts.

    ``only`` restricts the load to some station ids, e.g. after adding a station.
    """
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + timedelta(days=chunk_days), end)
        log.info("backfilling %s -> %s", cursor, chunk_end)
        try:
            ingest_metar_archive(cursor, chunk_end, only)
        except requests.RequestException:
            # The IEM archive is a free service and sometimes unreachable. For
            # the last few days aviationweather.gov has the same reports, so a
            # routine refresh can carry on; older history cannot.
            hours = (
                int(
                    (datetime.now(UTC) - datetime.combine(cursor, datetime.min.time(), UTC)).total_seconds()
                    // 3600
                )
                + 1
            )
            if hours > AWC_HISTORY_DAYS * 24:
                raise
            log.warning(
                "IEM archive unreachable; loading %s h of METARs from aviationweather.gov instead", hours
            )
            ingest_recent_metar(hours)
        ingest_previous_runs(cursor, chunk_end - timedelta(days=1), only)
        cursor = chunk_end
