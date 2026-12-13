"""Static configuration: which stations, models and variables the pipeline tracks.

Everything here is deliberately small and explicit. The same station list is
also shipped to dbt as a seed (``dbt/seeds/stations.csv``); a unit test keeps
the two in sync.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Station:
    icao: str
    city: str
    latitude: float
    longitude: float
    elevation_m: float


# These seven are the NZ airports whose METARs are distributed internationally
# (and so reach aviationweather.gov and the IEM archive). Regional airports
# such as Tauranga, Napier or Nelson only publish through MetService.
#
# Coordinates and elevations are the METAR station positions reported by
# aviationweather.gov. Open-Meteo is queried at exactly these points, with the
# station elevation passed through so its temperature downscaling matches the
# airfield rather than the average height of the model grid cell.
STATIONS: tuple[Station, ...] = (
    Station("NZAA", "Auckland", -37.008, 174.792, 7),
    Station("NZWN", "Wellington", -41.331, 174.806, 12),
    Station("NZCH", "Christchurch", -43.489, 172.532, 37),
    Station("NZQN", "Queenstown", -45.021, 168.739, 357),
    Station("NZHN", "Hamilton", -37.867, 175.332, 52),
    Station("NZOH", "Ohakea", -40.196, 175.381, 45),  # RNZAF base, 25 km from Palmerston North
    Station("NZDN", "Dunedin", -45.928, 170.198, 2),
)

# MetService automatic weather stations at the same airports, keyed by METAR id.
# These report every minute and measure rainfall in mm, which METAR does not.
# Ohakea is an RNZAF base and the MetService API denies access to its AWS.
METSERVICE_STATION_IDS: dict[str, str] = {
    "NZAA": "NZAAA",
    "NZWN": "NZWNA",
    "NZCH": "NZCHA",
    "NZQN": "NZQNA",
    "NZHN": "NZHNA",
    "NZDN": "NZDNA",
}

# Open-Meteo model identifiers. All four are global models with data over NZ
# in both the live and the "previous runs" API.
MODELS: tuple[str, ...] = (
    "ecmwf_ifs025",  # ECMWF IFS 0.25 deg
    "gfs_seamless",  # NOAA GFS
    "icon_seamless",  # DWD ICON
    "ukmo_seamless",  # UK Met Office Unified Model
)

# Variables compared with METAR observations. Units are chosen to match METAR
# (knots, hPa, degrees C) so no conversion is needed downstream.
FORECAST_VARIABLES: tuple[str, ...] = (
    "temperature_2m",
    "dew_point_2m",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "pressure_msl",
    "precipitation",  # mm over the preceding hour
    "precipitation_probability",  # %, not every model provides it
)

# The previous-runs API exposes `<variable>_previous_dayN` for N = 1..7, i.e.
# the value forecast for the same valid hour by the run that was current N*24h
# earlier. Day 0 is the most recent run.
PREVIOUS_RUN_DAYS: tuple[int, ...] = tuple(range(0, 8))

# Live forecast snapshots keep this many hours ahead of the fetch time.
SNAPSHOT_HORIZON_HOURS = 48


def metservice_api_key() -> str | None:
    """MetService API key, from the environment only. Never commit it."""
    return os.environ.get("METSERVICE_API_KEY") or None


def metservice_api_base() -> str:
    """Beta keys only work against the test host; override when that changes."""
    return os.environ.get(
        "METSERVICE_API_BASE", "https://test.api.observations.metservice.com/weather-stations/v2"
    ).rstrip("/")


def warehouse_path() -> Path:
    """Location of the DuckDB warehouse file (overridable for tests/Docker)."""
    return Path(os.environ.get("NZWEATHER_DUCKDB_PATH", "data/warehouse.duckdb"))
