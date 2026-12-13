"""MetService ingest: parsing, pacing through the API, and keeping it private.

The fixture is synthetic (real shape, made-up values): MetService's terms do
not allow redistributing their data, so no real payload is committed.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nzweather import clients, publish, tasks
from nzweather.warehouse import connect, upsert

FIXTURE = Path(__file__).parent / "fixtures" / "metservice_observations_synthetic.json"


def test_parse_keeps_only_top_of_hour():
    rows = clients.parse_metservice_observations(json.loads(FIXTURE.read_text()), "NZWN")
    assert [r["observed_at"] for r in rows] == [datetime(2026, 12, 1, 3), datetime(2026, 12, 1, 2)]
    first = rows[0]
    assert first["station_id"] == "NZWN" and first["metservice_station_id"] == "NZWNA"
    assert first["rain_1h_mm"] == 1.4
    assert first["present_weather"] == "-RA"
    assert rows[1]["wind_speed_kt"] is None


def test_parse_latest_endpoint_shape():
    payload = json.loads(FIXTURE.read_text())
    payload["observation"] = payload.pop("observations")[0]
    rows = clients.parse_metservice_observations(payload, "NZWN")
    assert len(rows) == 1


def test_parse_rejects_unexpected_units():
    payload = json.loads(FIXTURE.read_text())
    payload["metadata"]["units"]["wind_speed_10min_mean"] = "m s-1"
    with pytest.raises(ValueError, match="wind_speed_10min_mean"):
        clients.parse_metservice_observations(payload, "NZWN")


def test_ingest_needs_a_key(monkeypatch):
    monkeypatch.delenv("METSERVICE_API_KEY", raising=False)
    with pytest.raises(tasks.MissingApiKey):
        tasks.ingest_recent_metservice()


def test_ingest_walks_one_day_per_request(monkeypatch, tmp_path):
    monkeypatch.setenv("METSERVICE_API_KEY", "dummy")
    monkeypatch.setenv("NZWEATHER_DUCKDB_PATH", str(tmp_path / "w.duckdb"))
    monkeypatch.setattr(tasks.time, "sleep", lambda s: None)
    windows = []

    def fake_fetch(station_id, ms_id, start, end, api_key, base_url):
        windows.append((ms_id, start, end))
        return [{"station_id": station_id, "metservice_station_id": ms_id, "observed_at": start}]

    monkeypatch.setattr(tasks.clients, "fetch_metservice_observations", fake_fetch)
    n = tasks.ingest_metservice(
        datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 3, 12, tzinfo=UTC), only=["NZWN", "NZOH"]
    )
    # Ohakea has no accessible MetService station; Wellington takes 3 requests.
    assert [w[0] for w in windows] == ["NZWNA"] * 3
    assert all((end - start).total_seconds() <= 86400 for _, start, end in windows)
    assert n == 3


def test_metservice_rows_stay_out_of_public_dump(tmp_path, monkeypatch):
    monkeypatch.setenv("NZWEATHER_DUCKDB_PATH", str(tmp_path / "w.duckdb"))
    with connect() as con:
        upsert(
            con,
            "raw.metservice_obs_hourly",
            [{"station_id": "NZWN", "metservice_station_id": "NZWNA", "observed_at": datetime(2026, 12, 1)}],
        )
    publish.dump_raw(tmp_path / "dump")
    dumped = {p.name for p in (tmp_path / "dump").iterdir()}
    assert dumped and not any("metservice" in name for name in dumped)
