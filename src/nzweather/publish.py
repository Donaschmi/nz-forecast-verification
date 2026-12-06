"""Helpers for the public website and its scheduled refresh.

* ``export_site_data`` writes the dbt marts as small JSON files the static
  site in ``site/`` reads.
* ``dump_raw`` / ``load_raw`` move the raw tables in and out of Parquet. The
  GitHub Actions refresh keeps only these between runs: raw data is the source
  of truth, and dbt rebuilds everything else from it.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from nzweather.config import MODELS, STATIONS
from nzweather.warehouse import RAW_TABLES, connect

log = logging.getLogger(__name__)

RECENT_DAYS = 10
RECENT_LEAD_HOURS = 24
_PIVOT = "round(max(forecast_value) filter (where model = '{m}'), 1) as {m}"


def _rows(con, sql: str, params: list | None = None) -> dict:
    """Column-oriented result: {"columns": [...], "rows": [[...], ...]} keeps JSON small."""
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    rows = []
    for r in cur.fetchall():
        rows.append([v.isoformat(timespec="minutes") if isinstance(v, datetime) else v for v in r])
    return {"columns": cols, "rows": rows}


def export_site_data(out_dir: Path | str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        summary = con.execute(
            """
            select count(*), min(valid_at), max(valid_at), count(distinct station_id)
            from marts.fct_forecast_verification
            """
        ).fetchone()
        rain_first = con.execute(
            "select min(valid_at) from marts.fct_rain_verification where forecast_source = 'previous_runs'"
        ).fetchone()[0]
        meta = {
            "generated_at": datetime.now(UTC).isoformat(timespec="minutes"),
            "n_pairs": summary[0],
            "first_valid_at": summary[1].isoformat(timespec="minutes"),
            "last_valid_at": summary[2].isoformat(timespec="minutes"),
            "rain_first_valid_at": rain_first.isoformat(timespec="minutes") if rain_first else None,
            "stations": [
                {"id": s.icao, "city": s.city, "lat": s.latitude, "lon": s.longitude} for s in STATIONS
            ],
            "models": list(MODELS),
        }
        files = {
            "meta.json": meta,
            "skill.json": _rows(
                con,
                """
                select station_id, model, forecast_source, lead_hours, variable,
                       n_pairs, bias, mae, rmse
                from marts.mart_forecast_skill
                order by station_id, variable, model, forecast_source, lead_hours
                """,
            ),
            # Skill against the no-model baselines. Sums of squared errors, so
            # the site can pool places correctly before dividing.
            "skill_scores.json": _rows(
                con,
                """
                select station_id, model, lead_days, variable, baseline, n_pairs,
                       round(sse_model, 2) as sse_model, round(sse_baseline, 2) as sse_baseline
                from marts.mart_skill_scores
                order by station_id, variable, baseline, model, lead_days
                """,
            ),
            "lead_time_decay.json": _rows(
                con,
                """
                select model, variable, lead_days, n_pairs, mae, mae_vs_day1
                from marts.mart_lead_time_decay
                order by variable, model, lead_days
                """,
            ),
            "wind_sectors.json": _rows(
                con,
                """
                select city, model, lead_hours, observed_wind_sector, n_pairs, bias_kt, mae_kt
                from marts.mart_skill_by_wind_sector
                where lead_hours in (24, 72)
                """,
            ),
            # Rain: raw counts, so the site can sum them over places correctly.
            "rain_skill.json": _rows(
                con,
                """
                select station_id, model, forecast_source, lead_hours,
                       n_hours, hits, misses, false_alarms, correct_negatives
                from marts.mart_rain_skill
                order by station_id, model, forecast_source, lead_hours
                """,
            ),
            "rain_reliability.json": _rows(
                con,
                """
                -- The previous-runs archive has no probabilities, so these come
                -- from the hourly snapshots, 18 to 30 hours ahead.
                select station_id, model, probability_bucket_pct,
                       sum(n_hours) as n_hours, sum(n_rainy_hours) as n_rainy_hours
                from marts.mart_rain_reliability
                where lead_hours between 18 and 30
                group by all
                order by station_id, model, probability_bucket_pct
                """,
            ),
            # Forecast vs reality for the last few days: the observation plus
            # every model's day-ahead forecast for the same hour.
            "recent.json": _rows(
                con,
                f"""
                select station_id, variable, valid_at, round(observed_value, 1) as observed_value,
                       {", ".join(_PIVOT.format(m=m) for m in MODELS)}
                from marts.fct_forecast_verification
                where forecast_source = 'previous_runs'
                  and lead_hours = ?
                  and valid_at >= (select max(valid_at) from marts.fct_forecast_verification)
                                  - to_days({RECENT_DAYS})
                group by station_id, variable, valid_at, observed_value
                order by station_id, variable, valid_at
                """,
                [RECENT_LEAD_HOURS],
            ),
        }
    for name, payload in files.items():
        (out / name).write_text(json.dumps(payload, separators=(",", ":")))
        log.info("wrote %s (%.0f kB)", out / name, (out / name).stat().st_size / 1024)


def dump_raw(out_dir: Path | str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        for table in RAW_TABLES:
            path = out / f"{table}.parquet"
            con.execute(f"COPY {table} TO '{path}' (FORMAT parquet, COMPRESSION zstd)")
            log.info("dumped %s -> %s", table, path)


def load_raw(in_dir: Path | str) -> None:
    src = Path(in_dir)
    with connect() as con:
        for table in RAW_TABLES:
            path = src / f"{table}.parquet"
            if not path.exists():
                log.warning("no dump for %s, starting empty", table)
                continue
            # BY NAME: dumps made before a column was added still load.
            con.execute(f"INSERT OR REPLACE INTO {table} BY NAME SELECT * FROM read_parquet('{path}')")
            log.info("restored %s from %s", table, path)
