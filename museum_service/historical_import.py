"""Rehearse importing finalized historical records from a synthetic museum SQLite copy.

The source is opened read-only. No real provider records or live/projection fields are
accepted, and the target is a distinct sample archive that cannot enqueue refreshes.
"""
from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from collections.abc import Callable

import psycopg
from psycopg.types.json import Jsonb

from .database import connect, initialize
from .reference_archive import REFERENCE_OWNER

IMPORT_SLUG = "raccoons-reference-import"
IMPORT_NAME = "Raccoons Reference Migration (Sample)"
IMPORT_V2_SLUG = "raccoons-reference-import-v2"


def extract_sample_history(source: Path, *, schema_version: int = 1,
                           progress: Callable[[int, int], None] | None = None) -> dict:
    """Project a sample database onto the versioned, finalized archive contract.

    A missing or inconsistent finalized season fails the complete import rather than
    silently dropping it. Unfinished seasons are intentionally omitted.
    """
    if schema_version not in (1, 2):
        raise ValueError("Unsupported archive schema version")
    uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")
        marker = conn.execute("SELECT value FROM meta WHERE key = 'is_sample'").fetchone()
        if marker != ("1",):
            raise ValueError("Only synthetic museum SQLite sources are supported")
        seasons = conn.execute(
            "SELECT season, num_teams, end_week, last_completed_week FROM seasons "
            "WHERE is_finished = 1 ORDER BY season"
        ).fetchall()
        if not seasons:
            raise ValueError("No finalized seasons available")
        history = []
        for year, team_count, end_week, completed_week in seasons:
            if (type(year) is not int or type(team_count) is not int or team_count < 2
                    or type(end_week) is not int or type(completed_week) is not int
                    or end_week < 1 or completed_week < end_week):
                raise ValueError("Inconsistent finalized season metadata")
            ranks = conn.execute(
                "SELECT final_rank, name FROM teams WHERE season = ? ORDER BY final_rank", (year,)
            ).fetchall()
            if len(ranks) != team_count or [rank for rank, _ in ranks] != list(range(1, team_count + 1)):
                raise ValueError("Finalized season does not have a complete, unique ranking")
            names = [name for _, name in (ranks if schema_version == 2 else ranks[:2])]
            if any(not isinstance(name, str) or not name.strip() for name in names):
                raise ValueError("Finalized team names are missing")
            record = {"year": year, "champion": names[0], "runnerUp": names[1]}
            if schema_version == 2:
                record["standings"] = [{"rank": rank, "team": name} for rank, name in ranks]
            history.append(record)
            if progress is not None:
                progress(len(history), len(seasons))
    return {"schemaVersion": schema_version, "isSample": True, "seasons": history}


def import_sample_archive(source: Path, *, schema_version: int = 1) -> bool:
    """Import once, accept identical retries, and reject conflicting data.

    The rehearsal has its own fixed slug; the original sample reference tenant is
    never overwritten. A retry does not recreate a removed membership.
    """
    history = extract_sample_history(source, schema_version=schema_version)
    slug = IMPORT_V2_SLUG if schema_version == 2 else IMPORT_SLUG
    name = IMPORT_NAME if schema_version == 1 else "Raccoons Reference Standings Migration (Sample)"
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO archive_tenants (slug, name, historical_data) VALUES (%s, %s, %s) "
            "ON CONFLICT (slug) DO NOTHING RETURNING id",
            (slug, name, Jsonb(history)),
        ).fetchone()
        if row is None:
            existing = conn.execute(
                "SELECT historical_data FROM archive_tenants WHERE slug = %s", (slug,)
            ).fetchone()
            if existing is None or existing["historical_data"] != history:
                raise ValueError("Existing migration archive differs; no records were replaced")
            return False
        conn.execute(
            "INSERT INTO archive_memberships (subject, archive_id, role) VALUES (%s, %s, 'owner')",
            (REFERENCE_OWNER, row["id"]),
        )
        stored = conn.execute(
            "SELECT historical_data FROM archive_tenants WHERE id = %s", (row["id"],)
        ).fetchone()
        if stored is None or stored["historical_data"] != history:
            raise RuntimeError("Archive read-back verification failed; import rolled back")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Isolated synthetic SQLite source")
    parser.add_argument("--apply", action="store_true", help="Write to dedicated demo PostgreSQL database")
    parser.add_argument("--schema-version", type=int, choices=(1, 2), default=1,
                        help="1: podium only; 2: complete final standings")
    parser.add_argument("--progress", action="store_true", help="Show finalized sample seasons validated")
    args = parser.parse_args()
    try:
        def report(done: int, total: int) -> None:
            print(f"Validated {done}/{total} sample seasons (not yet imported).")
        history = extract_sample_history(args.source, schema_version=args.schema_version,
                                         progress=report if args.progress else None)
        if not args.apply:
            print(f"Validated {len(history['seasons'])} finalized sample seasons; no database writes.")
            return
        initialize()
        created = import_sample_archive(args.source, schema_version=args.schema_version)
        print("Migration archive imported and verified." if created else "Identical migration archive already exists.")
    except (OSError, sqlite3.Error, psycopg.Error, ValueError, RuntimeError):
        parser.exit(1, "Migration failed; check the synthetic source, finalized records and dedicated demo database.\n")


if __name__ == "__main__":
    main()
