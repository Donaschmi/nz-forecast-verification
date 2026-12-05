"""Build the climatology seed: what is "normal" at each airport, by month and hour.

Skill scores compare every model with a forecast that needs no model at all.
One such baseline is climatology: forecast the long-term average for that
place, month and hour of day. The verification data only starts in September
2026, far too short for an average, so the climatology comes from 15 years of
archived METARs (2011 to 2025) from the Iowa Environmental Mesonet.

The result is small (7 stations x 12 months x 24 hours) and changes only when
the year range does, so it is committed as a dbt seed
(``dbt/seeds/station_climatology.csv``) instead of being reloaded every run:

    python -m nzweather climatology

Only routine on-the-hour METARs are used, converted exactly as
``stg_metar__iem`` converts them, so the baseline and the observations it is
scored against share units and rounding.
"""

from __future__ import annotations

import csv
import logging
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from nzweather import clients
from nzweather.config import STATIONS

log = logging.getLogger(__name__)

FIRST_YEAR = 2011
LAST_YEAR = 2025  # inclusive; ends before the verification period starts
SEED_PATH = Path(__file__).resolve().parents[2] / "dbt" / "seeds" / "station_climatology.csv"
COLUMNS = ("temp_c", "dewpoint_c", "wind_speed_kt", "pressure_hpa")
# The archive holds the odd mistyped report (a QNH of 1693 hPa at Ohakea).
# Same plausibility ranges as the staging tests in dbt.
PLAUSIBLE = {
    "temp_c": (-30, 45),
    "dewpoint_c": (-40, 35),
    "wind_speed_kt": (0, 120),
    "pressure_hpa": (900, 1080),
}


def _convert(row: dict) -> dict:
    """Same conversions as dbt's stg_metar__iem."""

    def f_to_c(f):
        return None if f is None else round((f - 32) * 5 / 9, 1)

    return {
        "temp_c": f_to_c(row["tmpf"]),
        "dewpoint_c": f_to_c(row["dwpf"]),
        "wind_speed_kt": row["sknt"],
        "pressure_hpa": None if row["alti_inhg"] is None else round(row["alti_inhg"] * 33.8639),
    }


def summarise(rows: list[dict]) -> list[dict]:
    """Mean of each variable per (station, month, UTC hour), on-the-hour reports only."""
    sums: dict[tuple, dict[str, list[float]]] = defaultdict(lambda: {c: [] for c in COLUMNS})
    for row in rows:
        ts = row["observed_at"]
        if ts.minute != 0:
            continue
        values = _convert(row)
        bucket = sums[(row["station_id"], ts.month, ts.hour)]
        for c in COLUMNS:
            lo, hi = PLAUSIBLE[c]
            if values[c] is not None and lo <= values[c] <= hi:
                bucket[c].append(values[c])
    out = []
    for (station, month, hour), bucket in sorted(sums.items()):
        out.append(
            {
                "station_id": station,
                "month": month,
                "hour_utc": hour,
                "n_obs": len(bucket["temp_c"]),
                **{c: round(sum(v) / len(v), 2) if v else None for c, v in bucket.items()},
            }
        )
    return out


def build_seed(path: Path = SEED_PATH, first_year: int = FIRST_YEAR, last_year: int = LAST_YEAR) -> Path:
    rows: list[dict] = []
    for station in STATIONS:
        for year in range(first_year, last_year + 1):
            batch = clients.fetch_iem_asos([station.icao], date(year, 1, 1), date(year + 1, 1, 1))
            log.info("%s %d: %d reports", station.icao, year, len(batch))
            rows += batch
            time.sleep(0.5)  # be polite to a free archive
    summary = summarise(rows)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["station_id", "month", "hour_utc", "n_obs", *COLUMNS])
        writer.writeheader()
        writer.writerows(summary)
    log.info("wrote %d rows to %s", len(summary), path)
    return path
