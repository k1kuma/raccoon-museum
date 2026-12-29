"""Standalone, sample-only historical archive API with managed identity boundary.

No demo bearer-token fallback, onboarding, refresh or mutation routes are mounted.
A production deployment is intentionally not supported by this rehearsal.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

import psycopg
from fastapi import Depends, FastAPI, HTTPException

from .archive_access import archive_reader
from .archive_identity import verified_subject

app = FastAPI(title="Historical archive identity rehearsal", docs_url=None, redoc_url=None, openapi_url=None)


@contextmanager
def restricted_reader(subject: str):
    if not os.environ.get("MUSEUM_ARCHIVE_READER_DATABASE_URL"):
        raise HTTPException(503, "Restricted archive reader is not configured")
    try:
        with archive_reader(subject) as conn:
            yield conn
    except (RuntimeError, psycopg.Error):
        raise HTTPException(503, "Archive reader unavailable") from None


@app.get("/archives")
def archives(subject: str = Depends(verified_subject)):
    with restricted_reader(subject) as conn:
        return conn.execute(
            "SELECT a.slug, a.name, m.role FROM archive_tenants a "
            "JOIN archive_memberships m ON m.archive_id = a.id "
            "WHERE m.subject = %s AND a.historical_data->>'isSample' = 'true' ORDER BY a.slug", (subject,)
        ).fetchall()


@app.get("/archives/{slug}")
def archive_detail(slug: str, subject: str = Depends(verified_subject)):
    with restricted_reader(subject) as conn:
        result = conn.execute(
            "SELECT a.slug, a.name, m.role, a.historical_data AS data, a.provisioned_at "
            "FROM archive_tenants a JOIN archive_memberships m ON m.archive_id = a.id "
            "WHERE a.slug = %s AND m.subject = %s AND a.historical_data->>'isSample' = 'true'", (slug, subject)
        ).fetchone()
        if result is None:
            raise HTTPException(404, "Archive not found")
        return result
