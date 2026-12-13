"""DuckDB raw layer: DDL plus idempotent upserts.

The raw schema is "land what the API said, flattened": no unit conversion, no
dedup across sources. Every table has a natural primary key, and loads use
``INSERT OR REPLACE`` so any task can be re-run (or overlap the previous run's
window) without creating duplicates. That property is what makes the Airflow
retries and backfills safe.
"""

from __future__ import annotations

import json
import logging
import tempfile
from collections.abc import Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from nzweather.config import warehouse_path

log = logging.getLogger(__name__)

_FORECAST_COLS = """
    temperature_2m      DOUBLE,
    dew_point_2m        DOUBLE,
    wind_speed_10m      DOUBLE,
    wind_direction_10m  DOUBLE,
    wind_gusts_10m      DOUBLE,
    pressure_msl        DOUBLE,
    precipitation       DOUBLE,  -- mm over the preceding hour
    precipitation_probability DOUBLE,  -- %
"""

DDL = f"""
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.awc_metar (
    station_id     VARCHAR   NOT NULL,
    observed_at    TIMESTAMP NOT NULL,  -- UTC
    report_type    VARCHAR   NOT NULL,  -- METAR | SPECI
    temp_c         DOUBLE,
    dewpoint_c     DOUBLE,
    wind_dir_deg   DOUBLE,
    wind_speed_kt  DOUBLE,
    wind_gust_kt   DOUBLE,
    altimeter_hpa  DOUBLE,
    raw_text       VARCHAR,
    _loaded_at     TIMESTAMP NOT NULL,
    PRIMARY KEY (station_id, observed_at, report_type)
);

CREATE TABLE IF NOT EXISTS raw.iem_asos (
    station_id   VARCHAR   NOT NULL,
    observed_at  TIMESTAMP NOT NULL,  -- UTC
    tmpf         DOUBLE,              -- deg F
    dwpf         DOUBLE,              -- deg F
    drct         DOUBLE,              -- deg
    sknt         DOUBLE,              -- knots
    gust         DOUBLE,              -- knots
    alti_inhg    DOUBLE,              -- inches of mercury
    raw_text     VARCHAR   NOT NULL,
    _loaded_at   TIMESTAMP NOT NULL,
    PRIMARY KEY (station_id, observed_at, raw_text)
);

CREATE TABLE IF NOT EXISTS raw.openmeteo_previous_runs (
    station_id    VARCHAR   NOT NULL,
    model         VARCHAR   NOT NULL,
    valid_at      TIMESTAMP NOT NULL,  -- UTC
    previous_day  INTEGER   NOT NULL,  -- 0 = latest run, N = run current N*24h earlier
    {_FORECAST_COLS}
    _loaded_at    TIMESTAMP NOT NULL,
    PRIMARY KEY (station_id, model, valid_at, previous_day)
);

CREATE TABLE IF NOT EXISTS raw.openmeteo_forecast_snapshots (
    station_id  VARCHAR   NOT NULL,
    model       VARCHAR   NOT NULL,
    issued_at   TIMESTAMP NOT NULL,  -- UTC hour the snapshot was taken
    valid_at    TIMESTAMP NOT NULL,  -- UTC
    {_FORECAST_COLS}
    _loaded_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (station_id, model, issued_at, valid_at)
);

-- MetService data is licensed for private use only: it is not dumped with
-- the public raw tables and no mart or site export reads it.
CREATE TABLE IF NOT EXISTS raw.metservice_obs_hourly (
    station_id            VARCHAR   NOT NULL,  -- METAR id, e.g. NZWN
    metservice_station_id VARCHAR   NOT NULL,  -- MetService AWS id, e.g. NZWNA
    observed_at           TIMESTAMP NOT NULL,  -- UTC, top of the hour
    temp_c                DOUBLE,
    dewpoint_c            DOUBLE,
    relative_humidity_pct DOUBLE,
    wind_dir_deg          DOUBLE,              -- 10-min mean, degrees true
    wind_speed_kt         DOUBLE,              -- 10-min mean
    wind_gust_kt          DOUBLE,              -- 10-min max
    wind_gust_1h_max_kt   DOUBLE,
    msl_pressure_hpa      DOUBLE,
    rain_1h_mm            DOUBLE,              -- rain gauge, hour ending observed_at
    present_weather       VARCHAR,             -- METAR present-weather code
    _loaded_at            TIMESTAMP NOT NULL,
    PRIMARY KEY (station_id, observed_at)
);
"""

# Columns added after the first release. CREATE TABLE IF NOT EXISTS leaves an
# existing warehouse untouched, so new columns are added here explicitly.
MIGRATIONS = """
ALTER TABLE raw.openmeteo_previous_runs ADD COLUMN IF NOT EXISTS precipitation DOUBLE;
ALTER TABLE raw.openmeteo_previous_runs ADD COLUMN IF NOT EXISTS precipitation_probability DOUBLE;
ALTER TABLE raw.openmeteo_forecast_snapshots ADD COLUMN IF NOT EXISTS precipitation DOUBLE;
ALTER TABLE raw.openmeteo_forecast_snapshots ADD COLUMN IF NOT EXISTS precipitation_probability DOUBLE;
"""

# Tables that are dumped to the public `raw-data` release.
RAW_TABLES = (
    "raw.awc_metar",
    "raw.iem_asos",
    "raw.openmeteo_previous_runs",
    "raw.openmeteo_forecast_snapshots",
)

# Tables that stay in the local warehouse only (licence forbids redistribution).
PRIVATE_RAW_TABLES = ("raw.metservice_obs_hourly",)


@contextmanager
def connect(path: Path | str | None = None):
    path = Path(path or warehouse_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    try:
        con.execute(DDL)
        con.execute(MIGRATIONS)
        yield con
    finally:
        con.close()


def _json_default(o):
    if isinstance(o, datetime):
        return o.isoformat()
    raise TypeError(f"not JSON serialisable: {type(o)}")


def upsert(con: duckdb.DuckDBPyConnection, table: str, rows: Sequence[dict]) -> int:
    """Insert-or-replace ``rows`` into ``table``; returns the number of rows written.

    Rows are staged through a newline-delimited JSON file, which DuckDB reads
    far faster than row-by-row ``executemany``. Duplicate keys *within* one
    batch are collapsed to one row before the upsert.
    """
    if table not in RAW_TABLES + PRIVATE_RAW_TABLES:
        raise ValueError(f"unknown raw table {table!r}")
    if not rows:
        log.info("%s: nothing to load", table)
        return 0

    col_types = {
        name: dtype for name, dtype, *_ in con.execute(f"DESCRIBE {table}").fetchall() if name != "_loaded_at"
    }
    target_cols = list(col_types)
    pk_cols = [
        c
        for c in con.execute(
            """
            SELECT unnest(constraint_column_names)
            FROM duckdb_constraints()
            WHERE constraint_type = 'PRIMARY KEY'
              AND schema_name || '.' || table_name = ?
            """,
            [table],
        ).fetchall()
    ]
    pk = ", ".join(c[0] for c in pk_cols)
    loaded_at = datetime.now(UTC).replace(tzinfo=None)

    with tempfile.NamedTemporaryFile("w", suffix=".ndjson", delete=False) as fh:
        for row in rows:
            fh.write(json.dumps({c: row.get(c) for c in target_cols}, default=_json_default))
            fh.write("\n")
        tmp = fh.name

    try:
        columns = "{" + ", ".join(f"'{c}': '{col_types[c]}'" for c in target_cols) + "}"
        con.execute(
            f"""
            INSERT OR REPLACE INTO {table} ({", ".join(target_cols)}, _loaded_at)
            SELECT {", ".join(target_cols)}, ?::TIMESTAMP
            FROM read_json(?, format = 'newline_delimited', columns = {columns})
            QUALIFY row_number() OVER (PARTITION BY {pk}) = 1
            """,
            [loaded_at, tmp],
        )
    finally:
        Path(tmp).unlink(missing_ok=True)

    log.info("%s: upserted %d rows", table, len(rows))
    return len(rows)
