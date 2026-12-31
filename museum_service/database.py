"""Database access is intentionally scoped to the demo service only."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def connect():
    dsn = os.environ.get("MUSEUM_SERVICE_DATABASE_URL")
    if not dsn:
        raise RuntimeError("Set MUSEUM_SERVICE_DATABASE_URL to a dedicated prototype database.")
    conn = psycopg.connect(dsn, row_factory=dict_row)
    # Prevent accidentally initializing the demo schema in a production database.
    if not conn.execute("SELECT current_database() AS name").fetchone()["name"].endswith("_demo"):
        conn.close()
        raise RuntimeError("The prototype requires a dedicated database whose name ends in _demo.")
    return conn


def initialize() -> None:
    schema = Path(__file__).with_name("schema.sql").read_text()
    with connect() as conn:
        conn.execute(schema)


def seed_demo() -> None:
    """Idempotently create two distinct sample leagues and their demo owners."""
    with connect() as conn:
        for slug, name, owner in (("demo-one", "Demo League One", "demo-owner-one"),
                                  ("demo-two", "Demo League Two", "demo-owner-two")):
            league = conn.execute("INSERT INTO leagues (slug, name) VALUES (%s, %s) "
                                  "ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name RETURNING id",
                                  (slug, name)).fetchone()
            conn.execute("INSERT INTO memberships (subject, league_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                         (owner, league["id"]))
            conn.execute("INSERT INTO league_owners (subject, league_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                         (owner, league["id"]))
