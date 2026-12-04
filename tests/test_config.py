import csv
from pathlib import Path

from nzweather.config import STATIONS

SEED = Path(__file__).parents[1] / "dbt" / "seeds" / "stations.csv"


def test_station_seed_matches_config():
    with SEED.open() as fh:
        seed = {r["station_id"]: r for r in csv.DictReader(fh)}
    assert set(seed) == {s.icao for s in STATIONS}
    for s in STATIONS:
        assert seed[s.icao]["city"] == s.city
        assert float(seed[s.icao]["latitude"]) == s.latitude
        assert float(seed[s.icao]["longitude"]) == s.longitude
