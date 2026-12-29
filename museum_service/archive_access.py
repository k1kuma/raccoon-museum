"""Optional restricted PostgreSQL read connection for the sample archive API only."""
from __future__ import annotations

import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .database import connect


@contextmanager
def archive_reader(subject: str):
    """Bind a trusted authenticated subject to a single read transaction.

    With a separately configured reader DSN, fail closed if RLS is not active on
    both archive tables or if the role can write them. Without it only the original
    local demo's membership-filtered queries are available; never deploy that mode.
    """
    dsn = os.environ.get("MUSEUM_ARCHIVE_READER_DATABASE_URL")
    with (psycopg.connect(dsn, row_factory=dict_row) if dsn else connect()) as conn:
        if dsn:
            conn.execute("SET TRANSACTION READ ONLY")
            checks = conn.execute(
                "SELECT current_database() AS db, "
                "row_security_active('archive_tenants') AS tenants_rls, "
                "row_security_active('archive_memberships') AS memberships_rls, "
                "has_table_privilege('archive_tenants', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') "
                "OR has_table_privilege('archive_memberships', 'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') AS can_write"
            ).fetchone()
            if (not checks["db"].endswith("_demo") or not checks["tenants_rls"]
                    or not checks["memberships_rls"] or checks["can_write"]):
                raise RuntimeError("Archive reader requires a restricted demo database role with active RLS")
        conn.execute("SELECT set_config('museum.archive_subject', %s, true)", (subject,))
        yield conn
