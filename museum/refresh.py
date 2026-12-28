"""Staged, single-league refresh; the existing deployment workflow remains independent."""
from __future__ import annotations

import fcntl
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from . import db, ingest, stats
from .config import DATA_DIR, LeagueContext


def _snapshot(source: Path, destination: Path) -> None:
    # SQLite's backup API reads a consistent snapshot even if a writer is active.
    with closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)


def run(league: LeagueContext, args) -> int:
    state_dir = DATA_DIR / "leagues" / league.slug if league.slug == "raccoons" else league.database.parent
    state_dir.mkdir(parents=True, exist_ok=True)
    log_dir = state_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "refresh.log"

    def record(message: str) -> None:
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {message}\n")

    with (state_dir / "refresh.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"A refresh is already running for {league.slug}.")
            return 1
        source = args.source
        sample = source == "sample"
        database = league.sample_database if sample else league.database
        # Sample refreshes never overwrite real generated output.
        output = state_dir / "sample-generated" if sample else league.output
        record(f"START source={source}")
        stage = "prepare"
        try:
            database.parent.mkdir(parents=True, exist_ok=True)
            output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".refresh-db-", dir=database.parent) as db_temp, \
                 tempfile.TemporaryDirectory(prefix=".refresh-output-", dir=output.parent) as out_temp:
                staged_db = Path(db_temp) / "league.sqlite"
                if database.exists():
                    _snapshot(database, staged_db)
                elif sample:
                    raise ValueError("Sample database missing; run the sample command first.")
                if not sample:
                    stage = "import"
                    ingest_args = SimpleNamespace(db=staged_db, league_id=league.league_id, live=False,
                                                  delay=args.delay, time_budget=args.time_budget,
                                                  season=None, full=args.full, strict=True)
                    if ingest.run(ingest_args):
                        raise RuntimeError("Yahoo import failed or did not finish; staged data discarded.")
                if not db.has_league_data(staged_db):
                    raise RuntimeError("No league data available; staged data discarded.")
                stage = "statistics"
                staged_output = Path(out_temp) / "generated"
                # Preserve non-generated files (including the site's tracked .gitkeep)
                # just as the existing stats command does.
                if output.exists():
                    shutil.copytree(output, staged_output, symlinks=True)
                stats.build(staged_db, staged_output, live_path=(Path(db_temp) / "no-live.json") if sample else league.live,
                            league=league)
                previous = Path(out_temp) / "previous"
                stage = "publish"
                if output.exists():
                    os.replace(output, previous)
                try:
                    os.replace(staged_output, output)
                    if not sample:
                        os.chmod(staged_db, database.stat().st_mode & 0o777 if database.exists() else 0o600)
                        os.replace(staged_db, database)
                except OSError:
                    if output.exists():
                        os.replace(output, staged_output)
                    if previous.exists():
                        os.replace(previous, output)
                    raise
            record(f"SUCCESS source={source}")
            print(f"Refreshed {league.slug}; output: {output}; log: {log_path}")
            return 0
        except (Exception, SystemExit) as exc:
            # Avoid writing credentials or server responses into persistent logs.
            record(f"FAILED source={source} stage={stage} error={type(exc).__name__}")
            print(f"Refresh failed for {league.slug} during {stage} ({type(exc).__name__}); "
                  f"the published data was not replaced. Log: {log_path}")
            return 1
