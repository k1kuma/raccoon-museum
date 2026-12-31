"""Local demo API. Its environment-based tokens are not production authentication."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from psycopg.errors import UniqueViolation

from .database import connect
from .archive_access import archive_reader
from .league_access import league_reader, league_writer
from .sports import ScoringType, Sport, supports_demo_build

app = FastAPI(title="Museum multi-league demo", docs_url=None, redoc_url=None, openapi_url=None)


class DemoLeagueRequest(BaseModel):
    """A synthetic league only; real Yahoo IDs are not accepted here."""
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(min_length=1, max_length=48, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=1, max_length=80)
    sport: Sport = Sport.FOOTBALL
    scoring_type: ScoringType = ScoringType.HEAD_TO_HEAD_POINTS

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value


class DemoMemberRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=1, max_length=128)


class DemoSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_consolation: bool


def current_subject(authorization: str | None = Header(default=None)) -> str:
    try:
        tokens = json.loads(os.environ.get("MUSEUM_DEMO_TOKENS", "{}"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=503, detail="Demo authentication is not configured") from None
    if not isinstance(tokens, dict) or not tokens or any(
        not isinstance(key, str) or not key.isascii() or len(key) < 24 or not isinstance(value, str) or not value
        for key, value in tokens.items()
    ):
        raise HTTPException(status_code=503, detail="Demo authentication is not configured")
    supplied = authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else ""
    if not supplied.isascii():
        raise HTTPException(status_code=401, detail="Invalid credentials")
    subject = next((subject for token, subject in tokens.items() if secrets.compare_digest(token, supplied)), None)
    if not subject:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return subject


def visible_league(conn, slug: str, subject: str, *, lock: bool = False):
    league = conn.execute("SELECT l.id, l.slug, l.name, l.sport, l.scoring_type, m.role FROM leagues l JOIN memberships m ON m.league_id = l.id "
                          "WHERE l.slug = %s AND m.subject = %s" + (" FOR UPDATE OF m" if lock else ""), (slug, subject)).fetchone()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")
    return league


@app.get("/leagues")
def leagues(subject: str = Depends(current_subject)):
    with league_reader(subject) as conn:
        return conn.execute("SELECT l.slug, l.name, l.sport, l.scoring_type FROM leagues l JOIN memberships m ON m.league_id = l.id "
                            "WHERE m.subject = %s ORDER BY l.slug", (subject,)).fetchall()


@app.post("/demo/leagues", status_code=201)
def create_demo_league(data: DemoLeagueRequest, subject: str = Depends(current_subject)):
    """Create a sample museum and queue its first build as one transaction."""
    if not supports_demo_build(data.sport, data.scoring_type):
        raise HTTPException(status_code=422, detail="This sport and scoring combination is not supported in the demo yet")
    try:
        with connect() as conn:
            league = conn.execute("INSERT INTO leagues (slug, name, sport, scoring_type) VALUES (%s, %s, %s, %s) RETURNING id, slug, name",
                                  (data.slug, data.name, data.sport.value, data.scoring_type.value)).fetchone()
            conn.execute("INSERT INTO memberships (subject, league_id) VALUES (%s, %s)", (subject, league["id"]))
            conn.execute("INSERT INTO league_owners (subject, league_id) VALUES (%s, %s)", (subject, league["id"]))
            job = conn.execute("INSERT INTO refresh_jobs (league_id) VALUES (%s) RETURNING id, status",
                               (league["id"],)).fetchone()
            conn.execute("INSERT INTO demo_audit_events (league_id, actor, action) VALUES (%s, %s, 'league_created')", (league["id"], subject))
            return {"league": {"slug": league["slug"], "name": league["name"]}, "job": job, "sample": True}
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="Demo slug is already in use") from None


@app.get("/leagues/{slug}")
def league_detail(slug: str, subject: str = Depends(current_subject)):
    with league_reader(subject) as conn:
        league = visible_league(conn, slug, subject)
        return {key: league[key] for key in ("slug", "name", "sport", "scoring_type")}


@app.get("/demo/onboarding", include_in_schema=False)
def demo_onboarding():
    """Local synthetic onboarding; this does not connect to Yahoo."""
    return FileResponse(Path(__file__).with_name("onboarding.html"), headers={"Cache-Control": "no-store"})


@app.get("/leagues/{slug}/settings")
def league_settings(slug: str, subject: str = Depends(current_subject)):
    with league_reader(subject) as conn:
        league = visible_league(conn, slug, subject)
        return conn.execute("SELECT include_consolation FROM leagues WHERE id = %s", (league["id"],)).fetchone()


@app.put("/demo/leagues/{slug}/settings")
def update_demo_settings(slug: str, data: DemoSettingsRequest, subject: str = Depends(current_subject)):
    with league_writer(subject) as conn:
        league = visible_league(conn, slug, subject)
        if league["role"] != "owner":
            raise HTTPException(status_code=403, detail="Only a demo owner can update settings")
        if (league["sport"], league["scoring_type"]) != ("basketball", "head_to_head_points"):
            raise HTTPException(status_code=422, detail="This sample setting is available only for basketball points")
        conn.execute("UPDATE leagues SET include_consolation = %s WHERE id = %s", (data.include_consolation, league["id"]))
        conn.execute("INSERT INTO demo_audit_events (league_id, actor, action) VALUES (%s, %s, 'settings_updated')", (league["id"], subject))
        return {"include_consolation": data.include_consolation, "refresh_required": True}


@app.get("/leagues/{slug}/snapshot")
def snapshot(slug: str, subject: str = Depends(current_subject)):
    with league_reader(subject) as conn:
        league = visible_league(conn, slug, subject)
        result = conn.execute("SELECT data, generated_at FROM snapshots WHERE league_id = %s", (league["id"],)).fetchone()
        if not result:
            raise HTTPException(status_code=404, detail="No snapshot available")
        return result


@app.get("/leagues/{slug}/jobs")
def jobs(slug: str, subject: str = Depends(current_subject)):
    with league_reader(subject) as conn:
        league = visible_league(conn, slug, subject)
        return conn.execute("SELECT id, status, attempts, created_at, started_at, heartbeat_at, available_at, finished_at, error FROM refresh_jobs "
                            "WHERE league_id = %s ORDER BY id DESC LIMIT 20", (league["id"],)).fetchall()


@app.get("/leagues/{slug}/health")
def league_health(slug: str, subject: str = Depends(current_subject)):
    """Report this league's sample refresh state without exposing worker internals."""
    with league_reader(subject) as conn:
        league = visible_league(conn, slug, subject)
        job = conn.execute("SELECT status, attempts, heartbeat_at, available_at, finished_at, "
                           "(status = 'running' AND COALESCE(lease_expires_at, started_at, created_at) < now()) AS expired "
                           "FROM refresh_jobs WHERE league_id = %s ORDER BY id DESC LIMIT 1", (league["id"],)).fetchone()
        snapshot = conn.execute("SELECT generated_at FROM snapshots WHERE league_id = %s", (league["id"],)).fetchone()
        state = "not_started" if job is None else (
            "stalled" if job["expired"] else {"queued": "waiting", "running": "running", "failed": "failed",
                                               "succeeded": "healthy"}[job["status"]])
        return {"state": state, "latest_job": job, "snapshot_generated_at": snapshot["generated_at"] if snapshot else None}


@app.post("/leagues/{slug}/refresh", status_code=202)
def request_refresh(slug: str, subject: str = Depends(current_subject)):
    try:
        with league_writer(subject) as conn:
            league = visible_league(conn, slug, subject)
            if league["role"] != "owner":
                raise HTTPException(status_code=403, detail="Only a demo owner can request a refresh")
            job = conn.execute("INSERT INTO refresh_jobs (league_id) VALUES (%s) RETURNING id, status",
                               (league["id"],)).fetchone()
            conn.execute("INSERT INTO demo_audit_events (league_id, actor, action) VALUES (%s, %s, 'refresh_requested')", (league["id"], subject))
            return job
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="A refresh is already queued or running") from None


@app.post("/demo/leagues/{slug}/members", status_code=201)
def add_demo_member(slug: str, data: DemoMemberRequest, subject: str = Depends(current_subject)):
    """Grant read access only to an already configured fictional demo identity."""
    configured = json.loads(os.environ.get("MUSEUM_DEMO_TOKENS", "{}"))
    if data.subject not in configured.values():
        raise HTTPException(status_code=422, detail="Unknown demo subject")
    with league_writer(subject) as conn:
        league = visible_league(conn, slug, subject)
        if league["role"] != "owner":
            raise HTTPException(status_code=403, detail="Only a demo owner can manage members")
        member = conn.execute("INSERT INTO memberships (subject, league_id, role) VALUES (%s, %s, 'viewer') "
                              "ON CONFLICT DO NOTHING RETURNING subject, role", (data.subject, league["id"])).fetchone()
        if member is None:
            raise HTTPException(status_code=409, detail="Demo membership already exists")
        conn.execute("INSERT INTO demo_audit_events (league_id, actor, action, target) VALUES (%s, %s, 'viewer_added', %s)",
                     (league["id"], subject, data.subject))
        return member


@app.delete("/demo/leagues/{slug}/members/{member_subject}", status_code=204)
def remove_demo_member(slug: str, member_subject: str, subject: str = Depends(current_subject)):
    with league_writer(subject) as conn:
        league = visible_league(conn, slug, subject)
        if league["role"] != "owner":
            raise HTTPException(status_code=403, detail="Only a demo owner can manage members")
        deleted = conn.execute("DELETE FROM memberships WHERE league_id = %s AND subject = %s AND role = 'viewer' "
                               "RETURNING subject", (league["id"], member_subject)).fetchone()
        if not deleted:
            raise HTTPException(status_code=404, detail="Demo viewer not found")
        conn.execute("INSERT INTO demo_audit_events (league_id, actor, action, target) VALUES (%s, %s, 'viewer_removed', %s)",
                     (league["id"], subject, member_subject))


@app.get("/archives")
def archives(subject: str = Depends(current_subject)):
    """List only the pre-provisioned, read-only historical archives visible to a subject."""
    with archive_reader(subject) as conn:
        return conn.execute(
            "SELECT a.slug, a.name, m.role FROM archive_tenants a "
            "JOIN archive_memberships m ON m.archive_id = a.id "
            "WHERE m.subject = %s ORDER BY a.slug", (subject,),
        ).fetchall()


@app.get("/archives/{slug}")
def archive_detail(slug: str, subject: str = Depends(current_subject)):
    with archive_reader(subject) as conn:
        archive = conn.execute(
            "SELECT a.slug, a.name, m.role, a.historical_data AS data, a.provisioned_at "
            "FROM archive_tenants a JOIN archive_memberships m ON m.archive_id = a.id "
            "WHERE a.slug = %s AND m.subject = %s", (slug, subject),
        ).fetchone()
        if archive is None:
            raise HTTPException(status_code=404, detail="Archive not found")
        return archive
