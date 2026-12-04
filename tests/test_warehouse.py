from datetime import datetime

from nzweather.warehouse import connect, upsert


def _metar(temp):
    return {
        "station_id": "NZWN",
        "observed_at": datetime(2026, 12, 1, 0, 0),
        "report_type": "METAR",
        "temp_c": temp,
        "raw_text": "METAR NZWN ...",
    }


def test_upsert_is_idempotent(tmp_path):
    db = tmp_path / "w.duckdb"
    with connect(db) as con:
        upsert(con, "raw.awc_metar", [_metar(15.0)])
        upsert(con, "raw.awc_metar", [_metar(15.0)])
        assert con.execute("select count(*) from raw.awc_metar").fetchall() == [(1,)]


def test_upsert_replaces_on_key(tmp_path):
    db = tmp_path / "w.duckdb"
    with connect(db) as con:
        upsert(con, "raw.awc_metar", [_metar(15.0)])
        upsert(con, "raw.awc_metar", [_metar(16.0)])
        assert con.execute("select temp_c from raw.awc_metar").fetchall() == [(16.0,)]


def test_upsert_dedups_within_batch(tmp_path):
    db = tmp_path / "w.duckdb"
    with connect(db) as con:
        upsert(con, "raw.awc_metar", [_metar(15.0), _metar(15.0)])
        assert con.execute("select count(*) from raw.awc_metar").fetchall() == [(1,)]
