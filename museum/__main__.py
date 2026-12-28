"""CLI: python -m museum {sample,ingest,scrape,stats,managers}"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import yaml

from . import config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="museum")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sample = sub.add_parser("sample", help="generate the sample/fixture league database")
    p_sample.add_argument("--db", type=Path)

    p_ingest = sub.add_parser("ingest", help="pull data from Yahoo into SQLite (incremental)")
    p_ingest.add_argument("--db", type=Path)
    p_ingest.add_argument("--league-id")
    p_ingest.add_argument("--full", action="store_true", help="re-fetch everything, ignoring the cache")
    p_ingest.add_argument("--season", type=int, action="append", help="only ingest these season(s)")
    p_ingest.add_argument("--live", action="store_true",
                          help="only read the current week's scoreboard into data/live.json; the database is not touched")
    p_ingest.add_argument("--time-budget", type=float, default=330, help="minutes before stopping gracefully")
    p_ingest.add_argument("--delay", type=float, default=0.35, help="seconds between API calls")

    p_scrape = sub.add_parser("scrape", help="pull data from Yahoo's web pages using browser cookies (YAHOO_COOKIES)")
    p_scrape.add_argument("--db", type=Path)
    p_scrape.add_argument("--league-id", help="current season's league id (default: YAHOO_LEAGUE_ID)")
    p_scrape.add_argument("--seasons", help="season:league_id pairs (default: YAHOO_SEASONS or config.SEASONS)")
    p_scrape.add_argument("--full", action="store_true", help="re-fetch everything, ignoring the cache")
    p_scrape.add_argument("--season", type=int, action="append", help="only scrape these season(s)")
    p_scrape.add_argument("--time-budget", type=float, default=300, help="minutes before stopping gracefully")
    p_scrape.add_argument("--delay", type=float, default=2.0, help="seconds between page requests")
    p_scrape.add_argument("--live", action="store_true",
                          help="only read the current week's scoreboard (1 request) into data/live.json; "
                               "the database is not touched")

    p_stats = sub.add_parser("stats", help="compute stats JSON for the site")
    p_stats.add_argument("--db", type=Path, help="defaults to league.sqlite if present, else sample.sqlite")
    p_stats.add_argument("--out", type=Path)

    p_mgr = sub.add_parser("managers", help="list teams/GUIDs to help fill in data/managers.yaml")
    p_mgr.add_argument("--db", type=Path)

    p_refresh = sub.add_parser("refresh", help="refresh one league with isolated logs and staged output")
    p_refresh.add_argument("--source", choices=("api", "sample"), default="api")
    p_refresh.add_argument("--full", action="store_true", help="re-fetch all seasons")
    p_refresh.add_argument("--time-budget", type=float, default=300, help="minutes before stopping")
    p_refresh.add_argument("--delay", type=float, default=0.35, help="seconds between API calls")

    for subparser in (p_sample, p_ingest, p_scrape, p_stats, p_mgr, p_refresh):
        subparser.add_argument("--league", default="raccoons", help="league configuration slug (default: raccoons)")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # The legacy .env contains the original league's credentials. A different
    # league must be given its own credentials explicitly in the environment.
    if args.league == "raccoons":
        config.load_dotenv()
    try:
        league = config.league_context(args.league)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    primary = league.slug == "raccoons"
    if primary and os.environ.get("YAHOO_LEAGUE_ID"):
        from dataclasses import replace
        league = replace(league, league_id=os.environ["YAHOO_LEAGUE_ID"])

    if args.cmd == "refresh":
        from .refresh import run
        return run(league, args)
    elif args.cmd == "sample":
        from .sample import generate

        path = generate(args.db or league.sample_database)
        print(f"Sample league written to {path}")
    elif args.cmd == "ingest":
        from .ingest import run

        args.db = args.db or league.database
        args.league_id = args.league_id or (os.environ.get("YAHOO_LEAGUE_ID") if primary else None) or league.league_id
        args.live_out = league.live
        args.live_out.parent.mkdir(parents=True, exist_ok=True)
        return run(args)
    elif args.cmd == "scrape":
        from .scrape import run

        args.db = args.db or league.database
        args.league_id = args.league_id or (os.environ.get("YAHOO_LEAGUE_ID") if primary else None) or league.league_id
        args.seasons = args.seasons or (os.environ.get("YAHOO_SEASONS") if primary else None) or league.seasons
        args.live_out, args.logos_dir, args.league_name = league.live, league.logos, league.name
        args.live_out.parent.mkdir(parents=True, exist_ok=True)
        return run(args)
    elif args.cmd == "stats":
        from .stats import build

        from .db import has_league_data

        db_path = args.db or (league.database if has_league_data(league.database) else league.sample_database)
        if not db_path.exists():
            print(f"No database at {db_path}. Run `python -m museum sample` or `ingest` first.", file=sys.stderr)
            return 1
        out = args.out or league.output
        build(db_path, out, league=league)
        print(f"Stats from {db_path.name} written to {out}")
    elif args.cmd == "managers":
        from . import db

        args.db = args.db or league.database
        if not db.has_league_data(args.db):
            print(f"No league data in {args.db} yet — `python -m museum scrape` (or `ingest`) has to succeed first.\n"
                  "(The sample league's managers are already mapped in data/sample_managers.yaml.)", file=sys.stderr)
            return 1
        conn = db.connect(args.db)
        rows = conn.execute(
            "SELECT season, team_id, name, manager_guid, manager_nickname FROM teams ORDER BY manager_guid, season"
        ).fetchall()
        for r in rows:
            print(f"{r['season']}:{r['team_id']:<3} guid={r['manager_guid'] or '-':<28} "
                  f"nick={r['manager_nickname'] or '-':<16} team={r['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
