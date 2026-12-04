"""Parsers are tested against real payloads saved in tests/fixtures."""

import json
from datetime import datetime
from pathlib import Path

from nzweather import clients
from nzweather.config import FORECAST_VARIABLES

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_awc_metar():
    payload = json.loads((FIXTURES / "awc_metar_sample.json").read_text())
    rows = clients.parse_awc_metar(payload)
    assert rows, "fixture should contain at least one report"
    row = rows[0]
    assert row["station_id"] == "NZQN"
    assert row["report_type"] in {"METAR", "SPECI"}
    assert isinstance(row["observed_at"], datetime) and row["observed_at"].tzinfo is None
    assert row["raw_text"].startswith(("METAR", "SPECI"))


def test_parse_awc_metar_variable_wind_becomes_null():
    rows = clients.parse_awc_metar(
        [{"icaoId": "NZWN", "obsTime": 1796355000, "metarType": "METAR", "wdir": "VRB", "wspd": 2}]
    )
    assert rows[0]["wind_dir_deg"] is None
    assert rows[0]["wind_speed_kt"] == 2.0


def test_parse_iem_asos():
    rows = clients.parse_iem_asos((FIXTURES / "iem_asos_sample.csv").read_text())
    assert len(rows) == 3
    first = rows[0]
    assert first["station_id"] == "NZQN"
    assert first["observed_at"] == datetime(2026, 12, 1, 0, 0)
    assert first["tmpf"] == 53.6
    assert first["gust"] is None  # empty string in the CSV


def test_parse_previous_runs_multi_model():
    payload = json.loads((FIXTURES / "openmeteo_previous_runs_sample.json").read_text())
    models = ["ecmwf_ifs025", "gfs_seamless"]
    rows = clients.parse_openmeteo_previous_runs(payload, "NZQN", models, previous_days=[0, 1])
    assert {r["model"] for r in rows} == set(models)
    assert {r["previous_day"] for r in rows} == {0, 1}
    # 24 valid hours x 2 models x 2 lead days, all present in the fixture
    assert len(rows) == 24 * 2 * 2
    assert set(FORECAST_VARIABLES) <= set(rows[0])
    assert rows[0]["temperature_2m"] is not None


def test_parse_forecast_filters_to_horizon():
    issued = datetime(2026, 12, 4, 4)
    payload = {
        "hourly": {
            "time": ["2026-12-04T03:00", "2026-12-04T04:00", "2026-12-04T05:00", "2026-12-04T07:00"],
            "temperature_2m": [10, 11, 12, 13],
        }
    }
    rows = clients.parse_openmeteo_forecast(payload, "NZAA", ["ecmwf_ifs025"], issued, horizon_hours=2)
    # 03:00 is in the past, 07:00 is beyond the 2h horizon
    assert [r["valid_at"].hour for r in rows] == [4, 5]
    assert rows[0]["issued_at"] == issued
