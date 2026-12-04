"""Command-line entry point: run any ingestion step without Airflow.

python -m nzweather backfill --days 90
python -m nzweather metar
python -m nzweather snapshot
"""

from __future__ import annotations

import argparse
import logging
from datetime import UTC, date, datetime, timedelta

from nzweather import tasks


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="nzweather")
    sub = parser.add_subparsers(dest="cmd", required=True)

    bf = sub.add_parser("backfill", help="load past observations and forecasts")
    bf.add_argument("--days", type=int, default=30, help="days back from today (UTC)")
    bf.add_argument("--start", type=date.fromisoformat, help="first UTC date (overrides --days)")
    bf.add_argument("--end", type=date.fromisoformat, help="exclusive end date (default: today)")

    m = sub.add_parser("metar", help="load recent METARs from aviationweather.gov")
    m.add_argument("--hours", type=int, default=6)

    sub.add_parser("snapshot", help="store the current forecast for every station and model")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.cmd == "backfill":
        end = args.end or datetime.now(UTC).date()
        start = args.start or end - timedelta(days=args.days)
        tasks.backfill(start, end)
    elif args.cmd == "metar":
        tasks.ingest_recent_metar(args.hours)
    elif args.cmd == "snapshot":
        tasks.ingest_forecast_snapshot()


if __name__ == "__main__":
    main()
