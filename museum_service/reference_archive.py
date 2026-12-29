"""Provision an isolated, synthetic historical archive without onboarding or refreshes."""
from __future__ import annotations

from psycopg.types.json import Jsonb

from .database import connect, initialize

REFERENCE_SLUG = "raccoons-reference"
REFERENCE_NAME = "Raccoons Reference (Sample)"
REFERENCE_OWNER = "reference-archive-owner"


def sample_history() -> dict:
    """Return a fixed, fictional fixture of finalized historical records only."""
    return {
        "schemaVersion": 1,
        "isSample": True,
        "seasons": [
            {"year": 2024, "champion": "Sample Team A", "runnerUp": "Sample Team B"},
            {"year": 2025, "champion": "Sample Team C", "runnerUp": "Sample Team A"},
        ],
    }


def provision_reference() -> bool:
    """Create the archive and initial owner atomically; never overwrite or regrant.

    Return True only on initial provisioning. No live data or provider access is involved.
    """
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO archive_tenants (slug, name, historical_data) VALUES (%s, %s, %s) "
            "ON CONFLICT (slug) DO NOTHING RETURNING id",
            (REFERENCE_SLUG, REFERENCE_NAME, Jsonb(sample_history())),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            "INSERT INTO archive_memberships (subject, archive_id, role) VALUES (%s, %s, 'owner')",
            (REFERENCE_OWNER, row["id"]),
        )
        return True


if __name__ == "__main__":
    initialize()
    created = provision_reference()
    print("Sample reference archive provisioned." if created else "Sample reference archive already exists; unchanged.")
