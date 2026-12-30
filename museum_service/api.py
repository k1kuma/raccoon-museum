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


def visible_league(conn, slug: str, subject: str):
    league = conn.execute("SELECT l.id, l.slug, l.name, l.sport, l.scoring_type FROM leagues l JOIN memberships m ON m.league_id = l.id "
                          "WHERE l.slug = %s AND m.subject = %s", (slug, subject)).fetchone()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")
    return league


@app.get("/leagues")
def leagues(subject: str = Depends(current_subject)):
    with connect() as conn:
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
            job = conn.execute("INSERT INTO refresh_jobs (league_id) VALUES (%s) RETURNING id, status",
                               (league["id"],)).fetchone()
            return {"league": {"slug": league["slug"], "name": league["name"]}, "job": job, "sample": True}
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="Demo slug is already in use") from None


@app.get("/leagues/{slug}")
def league_detail(slug: str, subject: str = Depends(current_subject)):
    with connect() as conn:
        league = visible_league(conn, slug, subject)
        return {key: league[key] for key in ("slug", "name", "sport", "scoring_type")}


@app.get("/demo/onboarding", include_in_schema=False)
def demo_onboarding():
    """Local synthetic onboarding; this does not connect to Yahoo."""
    return FileResponse(Path(__file__).with_name("onboarding.html"), headers={"Cache-Control": "no-store"})


@app.get("/leagues/{slug}/snapshot")
def snapshot(slug: str, subject: str = Depends(current_subject)):
    with connect() as conn:
        league = visible_league(conn, slug, subject)
        result = conn.execute("SELECT data, generated_at FROM snapshots WHERE league_id = %s", (league["id"],)).fetchone()
        if not result:
            raise HTTPException(status_code=404, detail="No snapshot available")
        return result


@app.get("/leagues/{slug}/jobs")
def jobs(slug: str, subject: str = Depends(current_subject)):
    with connect() as conn:
        league = visible_league(conn, slug, subject)
        return conn.execute("SELECT id, status, created_at, started_at, finished_at, error FROM refresh_jobs "
                            "WHERE league_id = %s ORDER BY id DESC LIMIT 20", (league["id"],)).fetchall()


@app.post("/leagues/{slug}/refresh", status_code=202)
def request_refresh(slug: str, subject: str = Depends(current_subject)):
    try:
        with connect() as conn:
            league = visible_league(conn, slug, subject)
            return conn.execute("INSERT INTO refresh_jobs (league_id) VALUES (%s) RETURNING id, status",
                                (league["id"],)).fetchone()
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="A refresh is already queued or running") from None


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
