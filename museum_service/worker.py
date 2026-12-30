"""PostgreSQL-backed worker for synthetic league refreshes only."""
from __future__ import annotations

import json
import tempfile
import time
from datetime import date
from pathlib import Path

from psycopg.types.json import Jsonb

from museum import sample, stats
from museum.config import LeagueContext
from .database import connect
from .sports import supports_demo_build


def claim_job():
    with connect() as conn:
        job = conn.execute("SELECT j.id, j.league_id, l.slug, l.name, l.sport, l.scoring_type FROM refresh_jobs j "
                           "JOIN leagues l ON l.id = j.league_id WHERE j.status = 'queued' "
                           "ORDER BY j.id FOR UPDATE OF j SKIP LOCKED LIMIT 1").fetchone()
        if job:
            conn.execute("UPDATE refresh_jobs SET status = 'running', started_at = now() WHERE id = %s", (job["id"],))
        return job


def generate_sample(job: dict) -> dict:
    """Build a synthetic museum in a temporary directory, with no Yahoo access."""
    if not supports_demo_build(job["sport"], job["scoring_type"]):
        raise ValueError("Unsupported demo sport and scoring combination")
    with tempfile.TemporaryDirectory(prefix="museum-service-demo-") as temp:
        root = Path(temp)
        database = root / "sample.sqlite"
        sample.generate(database, today=date(2026, 11, 14), first_season=2024)
        league = LeagueContext(job["slug"], job["name"], "123456", "2026:123456", database, database,
                               root / "managers.yaml", root / "sample_managers.yaml", root / "live.json",
                               root / "logos", root / "generated")
        stats.build(database, league.output, league=league)
        return {path.stem: json.loads(path.read_text()) for path in sorted(league.output.glob("*.json"))}


def process_one() -> bool:
    job = claim_job()
    if not job:
        return False
    try:
        data = generate_sample(job)
        with connect() as conn:
            # Publish the snapshot and mark the job complete in one transaction.
            conn.execute("INSERT INTO snapshots (league_id, job_id, data) VALUES (%s, %s, %s) "
                         "ON CONFLICT (league_id) DO UPDATE SET job_id = EXCLUDED.job_id, "
                         "data = EXCLUDED.data, generated_at = now()", (job["league_id"], job["id"], Jsonb(data)))
            conn.execute("UPDATE refresh_jobs SET status = 'succeeded', finished_at = now() WHERE id = %s", (job["id"],))
    except Exception as exc:
        # Only the exception class is stored; never persist arbitrary exception data.
        with connect() as conn:
            conn.execute("UPDATE refresh_jobs SET status = 'failed', finished_at = now(), error = %s WHERE id = %s",
                         (type(exc).__name__, job["id"]))
    return True


def main() -> None:
    while True:
        if not process_one():
            time.sleep(2)


if __name__ == "__main__":
    main()
