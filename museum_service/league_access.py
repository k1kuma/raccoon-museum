"""Restricted, subject-bound reads for the local synthetic service."""
import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


@contextmanager
def league_reader(subject: str):
    dsn = os.environ.get("MUSEUM_LEAGUE_READER_DATABASE_URL")
    if not dsn:
        raise RuntimeError("League reader requires a restricted demo database role with active RLS")
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        checks = conn.execute(
            "SELECT current_database() AS db, "
            "row_security_active('leagues') AND row_security_active('memberships') AND row_security_active('league_owners') "
            "AND row_security_active('refresh_jobs') AND row_security_active('snapshots') AS rls, "
            "has_table_privilege('leagues', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('memberships', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('league_owners', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('refresh_jobs', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('snapshots', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') AS can_write"
        ).fetchone()
        if not checks["db"].endswith("_demo") or not checks["rls"] or checks["can_write"]:
            raise RuntimeError("League reader requires a restricted demo database role with active RLS")
        conn.execute("SELECT set_config('museum.league_subject', %s, true)", (subject,))
        yield conn


@contextmanager
def league_writer(subject: str):
    """Use an RLS-bound, narrowly granted demo role for existing-league actions."""
    dsn = os.environ.get("MUSEUM_LEAGUE_WRITER_DATABASE_URL")
    if not dsn:
        raise RuntimeError("League writer requires a restricted demo database role with active RLS")
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        checks = conn.execute(
            "SELECT current_database() AS db, row_security_active('leagues') AND "
            "row_security_active('memberships') AND row_security_active('league_owners') AND "
            "row_security_active('refresh_jobs') AND row_security_active('snapshots') AND "
            "row_security_active('demo_audit_events') AS rls, "
            "has_table_privilege('leagues', 'INSERT,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('memberships', 'UPDATE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('league_owners', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('refresh_jobs', 'UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('snapshots', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "has_table_privilege('demo_audit_events', 'SELECT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR "
            "EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = 'leagues'::regclass AND attnum > 0 AND NOT attisdropped "
            "AND attname <> 'include_consolation' AND has_column_privilege('leagues', attname, 'UPDATE')) AS overprivileged"
        ).fetchone()
        if not checks["db"].endswith("_demo") or not checks["rls"] or checks["overprivileged"]:
            raise RuntimeError("League writer requires a restricted demo database role with active RLS")
        conn.execute("SELECT set_config('museum.league_subject', %s, true)", (subject,))
        yield conn
