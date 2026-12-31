"""PostgreSQL-backed worker for synthetic league refreshes only."""
from __future__ import annotations

import json
import tempfile
import threading
import time
import uuid
from datetime import date
from pathlib import Path

from psycopg.types.json import Jsonb

from museum import sample, stats
from museum.config import LeagueContext
from .database import connect
from .sports import supports_demo_build
from . import sample_basketball, sample_categories

LEASE_MINUTES = 15
MAX_ATTEMPTS = 3
HEARTBEAT_SECONDS = 30


class RetryableRefreshError(Exception):
    """Explicitly classified temporary failure; arbitrary errors remain terminal."""


def heartbeat(job: dict) -> bool:
    with connect() as conn:
        row = conn.execute("UPDATE refresh_jobs SET heartbeat_at = now(), "
                           "lease_expires_at = now() + (%s * interval '1 minute') "
                           "WHERE id = %s AND status = 'running' AND lease_token = %s "
                           "AND lease_expires_at > now() RETURNING id",
                           (LEASE_MINUTES, job["id"], job["lease_token"])).fetchone()
        return row is not None


def _heartbeat_loop(job: dict, stop: threading.Event) -> None:
    while not stop.wait(HEARTBEAT_SECONDS):
        try:
            if not heartbeat(job):
                return
        except Exception:
            # A failed heartbeat must not extend the lease or leak connection details.
            return


def claim_job():
    with connect() as conn:
        # A dead worker's lease can be reclaimed a bounded number of times.
        conn.execute("UPDATE refresh_jobs SET status = 'failed', finished_at = now(), error = 'LeaseExpired', "
                     "lease_token = NULL, lease_expires_at = NULL WHERE status = 'running' AND attempts >= %s "
                     "AND COALESCE(lease_expires_at, started_at, created_at) < now()", (MAX_ATTEMPTS,))
        job = conn.execute("SELECT j.id, j.league_id, l.slug, l.name, l.sport, l.scoring_type, l.include_consolation FROM refresh_jobs j "
                           "JOIN leagues l ON l.id = j.league_id WHERE (j.status = 'queued' AND j.available_at <= now()) OR "
                           "(j.status = 'running' AND COALESCE(j.lease_expires_at, j.started_at, j.created_at) < now()) "
                           "ORDER BY j.id FOR UPDATE OF j SKIP LOCKED LIMIT 1").fetchone()
        if job:
            lease_token = uuid.uuid4()
            conn.execute("UPDATE refresh_jobs SET status = 'running', started_at = now(), heartbeat_at = now(), attempts = attempts + 1, "
                         "lease_token = %s, lease_expires_at = now() + (%s * interval '1 minute') WHERE id = %s",
                         (lease_token, LEASE_MINUTES, job["id"]))
            job["lease_token"] = lease_token
        return job


def generate_sample(job: dict) -> dict:
    """Build a synthetic museum in a temporary directory, with no Yahoo access."""
    if not supports_demo_build(job["sport"], job["scoring_type"]):
        raise ValueError("Unsupported demo sport and scoring combination")
    if job["scoring_type"] in ("head_to_head_categories", "rotisserie"):
        return sample_categories.build(job["name"], job["sport"], job["scoring_type"])
    if job["sport"] == "basketball":
        return sample_basketball.build(job["name"], include_consolation=job["include_consolation"])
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
    stop = threading.Event()
    pulse = threading.Thread(target=_heartbeat_loop, args=(job, stop), daemon=True)
    pulse.start()
    try:
        data = generate_sample(job)
        with connect() as conn:
            # Fencing prevents an expired worker from overwriting a newer result.
            owned = conn.execute("UPDATE refresh_jobs SET status = 'succeeded', finished_at = now(), "
                                 "lease_token = NULL, lease_expires_at = NULL WHERE id = %s AND status = 'running' "
                                 "AND lease_token = %s AND lease_expires_at > now() RETURNING id",
                                 (job["id"], job["lease_token"])).fetchone()
            if owned:
                conn.execute("INSERT INTO snapshots (league_id, job_id, data) VALUES (%s, %s, %s) "
                             "ON CONFLICT (league_id) DO UPDATE SET job_id = EXCLUDED.job_id, "
                             "data = EXCLUDED.data, generated_at = now()", (job["league_id"], job["id"], Jsonb(data)))
    except Exception as exc:
        # Only the exception class is stored; never persist arbitrary exception data.
        with connect() as conn:
            conn.execute("UPDATE refresh_jobs SET status = CASE WHEN %s AND attempts < %s THEN 'queued' ELSE 'failed' END, "
                         "available_at = CASE WHEN %s AND attempts < %s THEN now() + "
                         "(LEAST(300, 5 * power(2, attempts - 1)) * interval '1 second') ELSE available_at END, "
                         "finished_at = CASE WHEN %s AND attempts < %s THEN NULL ELSE now() END, error = %s, "
                         "lease_token = NULL, lease_expires_at = NULL WHERE id = %s AND status = 'running' "
                         "AND lease_token = %s AND lease_expires_at > now()",
                         (isinstance(exc, RetryableRefreshError), MAX_ATTEMPTS, isinstance(exc, RetryableRefreshError), MAX_ATTEMPTS,
                          isinstance(exc, RetryableRefreshError), MAX_ATTEMPTS, type(exc).__name__, job["id"], job["lease_token"]))
    finally:
        stop.set()
        pulse.join()
    return True


def main() -> None:
    while True:
        if not process_one():
            time.sleep(2)


if __name__ == "__main__":
    main()
