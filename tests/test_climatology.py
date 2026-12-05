from datetime import datetime

from nzweather.climatology import summarise


def _row(ts, tmpf=50.0, alti=29.92, station="NZWN"):
    return {
        "station_id": station,
        "observed_at": ts,
        "tmpf": tmpf,
        "dwpf": 41.0,
        "sknt": 10.0,
        "alti_inhg": alti,
    }


def test_averages_on_the_hour_reports_by_station_month_and_hour():
    rows = [
        _row(datetime(2015, 1, 1, 3, 0), tmpf=50.0),  # 10.0 C
        _row(datetime(2016, 1, 9, 3, 0), tmpf=59.0),  # 15.0 C
        _row(datetime(2016, 1, 9, 3, 30), tmpf=95.0),  # half-hourly report: ignored
    ]
    (cell,) = summarise(rows)
    assert (cell["station_id"], cell["month"], cell["hour_utc"]) == ("NZWN", 1, 3)
    assert cell["n_obs"] == 2
    assert cell["temp_c"] == 12.5
    assert cell["pressure_hpa"] == 1013


def test_drops_implausible_values():
    rows = [_row(datetime(2015, 7, 1, 3, 0), alti=50.0), _row(datetime(2016, 7, 1, 3, 0))]
    (cell,) = summarise(rows)
    assert cell["pressure_hpa"] == 1013
    assert cell["temp_c"] == 10.0
