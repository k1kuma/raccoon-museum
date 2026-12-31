"""Restricted sample-only league API with managed-identity scope checks.

No demo-token fallback, self-service provisioning, membership management or real data.
"""
from fastapi import Depends, FastAPI, HTTPException

from . import api
from .league_identity import verified_league_read, verified_league_write

app = FastAPI(title="Sample league identity rehearsal", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/leagues")
def leagues(subject: str = Depends(verified_league_read)):
    return api.leagues(subject)


@app.get("/leagues/{slug}")
def league_detail(slug: str, subject: str = Depends(verified_league_read)):
    return api.league_detail(slug, subject)


@app.get("/leagues/{slug}/snapshot")
def snapshot(slug: str, subject: str = Depends(verified_league_read)):
    result = api.snapshot(slug, subject)
    if result["data"].get("meta", {}).get("isSample") is not True:
        raise HTTPException(404, "Sample snapshot not found")
    return result


@app.get("/leagues/{slug}/health")
def health(slug: str, subject: str = Depends(verified_league_read)):
    return api.league_health(slug, subject)


@app.post("/leagues/{slug}/refresh", status_code=202)
def refresh(slug: str, subject: str = Depends(verified_league_write)):
    return api.request_refresh(slug, subject)
