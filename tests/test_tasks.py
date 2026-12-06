"""Backfill falls back to aviationweather.gov when the IEM archive is down."""

from datetime import UTC, date, datetime, timedelta

import pytest
import requests

from nzweather import tasks


@pytest.fixture
def calls(monkeypatch):
    seen = {"awc_hours": [], "previous_runs": 0}

    def iem_down(*args, **kwargs):
        raise requests.ConnectionError("Network is unreachable")

    monkeypatch.setattr(tasks, "ingest_metar_archive", iem_down)
    monkeypatch.setattr(tasks, "ingest_recent_metar", lambda hours: seen["awc_hours"].append(hours))
    monkeypatch.setattr(tasks, "ingest_previous_runs", lambda *a, **k: seen.__setitem__("previous_runs", 1))
    return seen


def test_recent_backfill_uses_awc_when_iem_is_down(calls):
    today = datetime.now(UTC).date()
    tasks.backfill(today - timedelta(days=3), today)
    assert calls["awc_hours"] and 72 < calls["awc_hours"][0] <= 96
    assert calls["previous_runs"]


def test_old_backfill_still_fails_when_iem_is_down(calls):
    with pytest.raises(requests.ConnectionError):
        tasks.backfill(date(2026, 9, 1), date(2026, 9, 8))
