"""Thin HTTP clients for the upstream sources.

Each ``fetch_*`` function returns a list of flat dicts whose keys match the
columns of the corresponding raw table in ``warehouse.py``. Parsing is split
from fetching (``parse_*``) so it can be unit-tested against saved payloads.

No transformation beyond flattening happens here: unit conversion, dedup and
joins all live in dbt.
"""

from __future__ import annotations

import csv
import io
import logging
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from nzweather.config import FORECAST_VARIABLES, PREVIOUS_RUN_DAYS, Station

log = logging.getLogger(__name__)

AWC_METAR_URL = "https://aviationweather.gov/api/data/metar"
IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
OPENMETEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPENMETEO_PREVIOUS_RUNS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

USER_AGENT = "nz-forecast-verification/0.1 (+https://github.com/Donaschmi/nz-forecast-verification)"


def _session() -> requests.Session:
    # Open-Meteo's previous-runs server sometimes drops TLS handshakes for a
    # while, so retry generously: 8 attempts with 2-second exponential backoff
    # spans about 4 minutes.
    retry = Retry(
        total=8,
        backoff_factor=2,
        backoff_max=60,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    s = requests.Session()
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.headers["User-Agent"] = USER_AGENT
    return s


def _get(url: str, params: dict | list) -> requests.Response:
    # (connect, read): the previous-runs API can take over a minute on long ranges.
    resp = _session().get(url, params=params, timeout=(30, 180))
    resp.raise_for_status()
    return resp


def _utc_naive(dt: datetime) -> datetime:
    """All timestamps are stored as naive UTC in the warehouse."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def _num(value) -> float | None:
    """Coerce API values to float; things like 'VRB' or '' become NULL."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Observations: aviationweather.gov (recent, ~8 days of history)
# --------------------------------------------------------------------------


def parse_awc_metar(payload: Sequence[dict]) -> list[dict]:
    rows = []
    for ob in payload:
        rows.append(
            {
                "station_id": ob["icaoId"],
                "observed_at": _utc_naive(datetime.fromtimestamp(ob["obsTime"], tz=UTC)),
                "report_type": ob.get("metarType"),
                "temp_c": _num(ob.get("temp")),
                "dewpoint_c": _num(ob.get("dewp")),
                "wind_dir_deg": _num(ob.get("wdir")),  # 'VRB' -> NULL
                "wind_speed_kt": _num(ob.get("wspd")),
                "wind_gust_kt": _num(ob.get("wgst")),
                "altimeter_hpa": _num(ob.get("altim")),
                "raw_text": ob.get("rawOb"),
            }
        )
    return rows


def fetch_awc_metar(station_ids: Iterable[str], hours: int = 6) -> list[dict]:
    """Latest METAR/SPECI reports for the given stations, ``hours`` back from now."""
    resp = _get(
        AWC_METAR_URL,
        {"ids": ",".join(station_ids), "format": "json", "hours": hours},
    )
    # The API answers 204 with an empty body when there is nothing to report.
    return parse_awc_metar(resp.json() if resp.content else [])


# --------------------------------------------------------------------------
# Observations: Iowa Environmental Mesonet ASOS archive (years of history)
# --------------------------------------------------------------------------


def parse_iem_asos(text: str) -> list[dict]:
    rows = []
    for rec in csv.DictReader(io.StringIO(text)):
        rows.append(
            {
                "station_id": rec["station"],
                "observed_at": datetime.strptime(rec["valid"], "%Y-%m-%d %H:%M"),
                "tmpf": _num(rec.get("tmpf")),
                "dwpf": _num(rec.get("dwpf")),
                "drct": _num(rec.get("drct")),
                "sknt": _num(rec.get("sknt")),
                "gust": _num(rec.get("gust")),
                "alti_inhg": _num(rec.get("alti")),
                "raw_text": rec.get("metar"),
            }
        )
    return rows


def fetch_iem_asos(station_ids: Iterable[str], start: date, end: date) -> list[dict]:
    """Archived METARs for [start, end) (UTC dates)."""
    params: list[tuple[str, str]] = [("station", s) for s in station_ids]
    params += [("data", d) for d in ("tmpf", "dwpf", "drct", "sknt", "gust", "alti", "metar")]
    params += [
        ("year1", str(start.year)),
        ("month1", str(start.month)),
        ("day1", str(start.day)),
        ("year2", str(end.year)),
        ("month2", str(end.month)),
        ("day2", str(end.day)),
        ("tz", "Etc/UTC"),
        ("format", "onlycomma"),
        ("latlon", "no"),
        ("missing", "empty"),
        ("trace", "empty"),
        # 3 = routine METAR, 4 = SPECI
        ("report_type", "3"),
        ("report_type", "4"),
    ]
    return parse_iem_asos(_get(IEM_ASOS_URL, params).text)


# --------------------------------------------------------------------------
# Observations: MetService automatic weather stations (private, needs a key)
# --------------------------------------------------------------------------

# Fields kept from each top-of-hour record, renamed to raw column names. The
# 1-hour aggregates at HH:00 cover the hour ending then, which lines up with
# Open-Meteo's "precipitation over the preceding hour".
METSERVICE_FIELDS = {
    "air_temperature_1min_mean": "temp_c",
    "dew_point_temperature_1min_mean": "dewpoint_c",
    "relative_humidity_1min_mean": "relative_humidity_pct",
    "wind_from_direction_10min_mean": "wind_dir_deg",
    "wind_speed_10min_mean": "wind_speed_kt",
    "wind_gust_speed_10min_max": "wind_gust_kt",
    "wind_gust_speed_1h_max": "wind_gust_1h_max_kt",
    "msl_pressure_1min_mean": "msl_pressure_hpa",
    "rainfall_1h_sum": "rain_1h_mm",
    "present_weather_metar_code_15min": "present_weather",
}

# The units this parser assumes. A change upstream should fail loudly rather
# than land knots as m/s.
METSERVICE_UNITS = {
    "air_temperature_1min_mean": "degC",
    "wind_speed_10min_mean": "kt",
    "msl_pressure_1min_mean": "hPa",
    "rainfall_1h_sum": "mm",
}

# MetService allows about 30 requests a minute per client.
METSERVICE_MIN_INTERVAL_S = 2.1


def parse_metservice_observations(payload: dict, station_id: str) -> list[dict]:
    """Top-of-hour records from a MetService observations response.

    ``station_id`` is the METAR id the rows are stored under, so MetService
    and METAR observations of the same airport join on one key.
    """
    units = payload.get("metadata", {}).get("units", {})
    for field, unit in METSERVICE_UNITS.items():
        if field in units and units[field] != unit:
            raise ValueError(f"MetService {field} is in {units[field]!r}, expected {unit!r}")

    records = payload.get("observations")
    if records is None and "observation" in payload:  # the /latest endpoint
        records = [payload["observation"]]

    rows = []
    for rec in records or []:
        observed_at = _utc_naive(datetime.fromisoformat(rec["observation_time"].replace("Z", "+00:00")))
        if observed_at.minute != 0:
            continue
        row = {
            "station_id": station_id,
            "metservice_station_id": payload["station_id"],
            "observed_at": observed_at,
        }
        for field, column in METSERVICE_FIELDS.items():
            value = rec.get(field)
            row[column] = value if column == "present_weather" else _num(value)
        rows.append(row)
    return rows


def fetch_metservice_observations(
    station_id: str, metservice_id: str, start: datetime, end: datetime, api_key: str, base_url: str
) -> list[dict]:
    """Hourly MetService observations for [start, end], at most one day per call."""
    resp = _session().get(
        f"{base_url}/stations/{metservice_id}/observations",
        params={
            "from_date_time": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "to_date_time": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=(30, 120),
    )
    resp.raise_for_status()
    return parse_metservice_observations(resp.json(), station_id)


# --------------------------------------------------------------------------
# Forecasts: Open-Meteo
# --------------------------------------------------------------------------


def _openmeteo_params(station: Station, models: Sequence[str], hourly: Sequence[str]) -> dict:
    return {
        "latitude": station.latitude,
        "longitude": station.longitude,
        "elevation": station.elevation_m,
        "hourly": ",".join(hourly),
        "models": ",".join(models),
        "timezone": "GMT",
        "wind_speed_unit": "kn",
    }


def _series_key(variable: str, model: str, n_models: int, previous_day: int | None = None) -> str:
    key = variable if not previous_day else f"{variable}_previous_day{previous_day}"
    # Open-Meteo only suffixes the model name when more than one model is requested.
    return f"{key}_{model}" if n_models > 1 else key


def parse_openmeteo_previous_runs(
    payload: dict, station_id: str, models: Sequence[str], previous_days: Sequence[int] = PREVIOUS_RUN_DAYS
) -> list[dict]:
    hourly = payload["hourly"]
    times = [datetime.fromisoformat(t) for t in hourly["time"]]
    rows = []
    for model in models:
        for day in previous_days:
            series = {
                v: hourly.get(_series_key(v, model, len(models), day)) or [None] * len(times)
                for v in FORECAST_VARIABLES
            }
            for i, valid_at in enumerate(times):
                values = {v: series[v][i] for v in FORECAST_VARIABLES}
                if all(x is None for x in values.values()):
                    continue  # model has no run for this lead/hour
                rows.append(
                    {
                        "station_id": station_id,
                        "model": model,
                        "valid_at": valid_at,
                        "previous_day": day,
                        **values,
                    }
                )
    return rows


def fetch_openmeteo_previous_runs(
    station: Station, models: Sequence[str], start: date, end: date
) -> list[dict]:
    """Forecasts for valid hours in [start, end] (inclusive UTC dates), for every lead day."""
    hourly = [
        v if day == 0 else f"{v}_previous_day{day}" for day in PREVIOUS_RUN_DAYS for v in FORECAST_VARIABLES
    ]
    params = _openmeteo_params(station, models, hourly)
    params.update(start_date=start.isoformat(), end_date=end.isoformat())
    payload = _get(OPENMETEO_PREVIOUS_RUNS_URL, params).json()
    return parse_openmeteo_previous_runs(payload, station.icao, models)


def parse_openmeteo_forecast(
    payload: dict, station_id: str, models: Sequence[str], issued_at: datetime, horizon_hours: int
) -> list[dict]:
    hourly = payload["hourly"]
    rows = []
    for model in models:
        series = {v: hourly.get(_series_key(v, model, len(models))) or [] for v in FORECAST_VARIABLES}
        for i, t in enumerate(hourly["time"]):
            valid_at = datetime.fromisoformat(t)
            lead_hours = (valid_at - issued_at).total_seconds() / 3600
            if lead_hours < 0 or lead_hours > horizon_hours:
                continue
            values = {v: (series[v][i] if i < len(series[v]) else None) for v in FORECAST_VARIABLES}
            if all(x is None for x in values.values()):
                continue
            rows.append(
                {
                    "station_id": station_id,
                    "model": model,
                    "issued_at": issued_at,
                    "valid_at": valid_at,
                    **values,
                }
            )
    return rows


def fetch_openmeteo_forecast(
    station: Station, models: Sequence[str], issued_at: datetime, horizon_hours: int
) -> list[dict]:
    """Snapshot of the forecast as served right now, for the next ``horizon_hours``.

    ``issued_at`` is the hour the snapshot represents (the fetch time floored
    to the hour). Lead time downstream is ``valid_at - issued_at``: the age of
    the forecast as a user of the API would have seen it.
    """
    params = _openmeteo_params(station, models, FORECAST_VARIABLES)
    params.update(forecast_days=3)
    payload = _get(OPENMETEO_FORECAST_URL, params).json()
    return parse_openmeteo_forecast(payload, station.icao, models, _utc_naive(issued_at), horizon_hours)
