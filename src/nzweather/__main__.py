"""Command-line entry point: run any ingestion step without Airflow.

python -m nzweather backfill --days 90
python -m nzweather metar
python -m nzweather snapshot
python -m nzweather metservice --hours 6        (needs METSERVICE_API_KEY)
python -m nzweather metservice --start 2026-11-05
python -m nzweather export-site site/data
python -m nzweather climatology
python -m nzweather dump-raw snapshot_dir / load-raw snapshot_dir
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
    bf.add_argument("--stations", nargs="+", help="only these ICAO ids (default: all)")

    m = sub.add_parser("metar", help="load recent METARs from aviationweather.gov")
    m.add_argument("--hours", type=int, default=6)

    ms = sub.add_parser("metservice", help="load MetService AWS observations (needs METSERVICE_API_KEY)")
    ms.add_argument("--hours", type=int, default=6, help="hours back from now")
    ms.add_argument("--start", type=date.fromisoformat, help="first UTC date (overrides --hours)")
    ms.add_argument("--end", type=date.fromisoformat, help="exclusive end date (default: now)")
    ms.add_argument("--stations", nargs="+", help="only these ICAO ids (default: all)")

    sub.add_parser("snapshot", help="store the current forecast for every station and model")
    sub.add_parser("climatology", help="rebuild dbt/seeds/station_climatology.csv from the METAR archive")

    for name, help_text in (
        ("export-site", "write the marts as JSON for the static website"),
        ("dump-raw", "save the raw tables as Parquet"),
        ("load-raw", "restore the raw tables from Parquet"),
    ):
        sub.add_parser(name, help=help_text).add_argument("directory")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.cmd == "backfill":
        end = args.end or datetime.now(UTC).date()
        start = args.start or end - timedelta(days=args.days)
        tasks.backfill(start, end, only=args.stations)
    elif args.cmd == "metar":
        tasks.ingest_recent_metar(args.hours)
    elif args.cmd == "metservice":
        if args.start:
            midnight = datetime.min.time()
            start = datetime.combine(args.start, midnight, UTC)
            end = datetime.combine(args.end, midnight, UTC) if args.end else datetime.now(UTC)
            tasks.ingest_metservice(start, end, args.stations)
        else:
            tasks.ingest_recent_metservice(args.hours)
    elif args.cmd == "snapshot":
        tasks.ingest_forecast_snapshot()
    elif args.cmd == "climatology":
        from nzweather import climatology

        climatology.build_seed()
    else:
        from nzweather import publish

        {"export-site": publish.export_site_data, "dump-raw": publish.dump_raw, "load-raw": publish.load_raw}[
            args.cmd
        ](args.directory)


if __name__ == "__main__":
    main()
