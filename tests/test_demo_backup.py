"""Restore rehearsal using only newly created, disposable sample databases."""
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.types.json import Jsonb

from museum_service import database


def _client_env(dsn: str) -> dict[str, str]:
    fields = conninfo_to_dict(dsn)
    names = {"dbname": "PGDATABASE", "host": "PGHOST", "hostaddr": "PGHOSTADDR", "port": "PGPORT",
             "user": "PGUSER", "password": "PGPASSWORD", "sslmode": "PGSSLMODE",
             "sslrootcert": "PGSSLROOTCERT", "sslcert": "PGSSLCERT", "sslkey": "PGSSLKEY",
             "connect_timeout": "PGCONNECT_TIMEOUT", "options": "PGOPTIONS"}
    if set(fields) - set(names):
        raise ValueError("Unsupported test database connection option")
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    env.update({names[key]: value for key, value in fields.items()})
    return env


def test_synthetic_database_backup_and_restore(monkeypatch, tmp_path):
    dsn = os.environ.get("MUSEUM_SERVICE_TEST_DSN")
    if not dsn:
        pytest.skip("Set MUSEUM_SERVICE_TEST_DSN to a dedicated museum_test_demo database")
    bin_dir = os.environ.get("MUSEUM_POSTGRES_BIN")
    dump = str(Path(bin_dir) / "pg_dump") if bin_dir else shutil.which("pg_dump")
    restore = str(Path(bin_dir) / "pg_restore") if bin_dir else shutil.which("pg_restore")
    if not dump or not restore or not Path(dump).is_file() or not Path(restore).is_file():
        pytest.skip("PostgreSQL backup tools are unavailable")

    suffix = uuid.uuid4().hex[:12]
    source = f"museum_backup_{suffix}_demo"
    target = f"museum_restore_{suffix}_demo"
    created = []
    with psycopg.connect(dsn, autocommit=True) as admin:
        assert admin.execute("SELECT current_database()").fetchone()[0] == "museum_test_demo"
        try:
            for name in (source, target):
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
                created.append(name)
            source_dsn, target_dsn = (make_conninfo(dsn, dbname=name) for name in (source, target))
            monkeypatch.setenv("MUSEUM_SERVICE_DATABASE_URL", source_dsn)
            database.initialize()
            database.seed_demo()
            with database.connect() as conn:
                league = conn.execute("SELECT id FROM leagues WHERE slug = 'demo-one'").fetchone()
                job = conn.execute("INSERT INTO refresh_jobs (league_id, status) VALUES (%s, 'succeeded') RETURNING id",
                                   (league["id"],)).fetchone()
                conn.execute("INSERT INTO snapshots (league_id, job_id, data) VALUES (%s, %s, %s)",
                             (league["id"], job["id"], Jsonb({"isSample": True, "label": "backup rehearsal"})))
            backup = tmp_path / "synthetic.dump"
            dump_env = _client_env(source_dsn)
            restore_env = _client_env(target_dsn)
            # Connection strings stay out of process arguments and failure output.
            subprocess.run([dump, "--format=custom", "--file", str(backup)], env=dump_env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run([restore, "--dbname", target, "--no-owner", "--no-privileges", "--exit-on-error", str(backup)],
                           env=restore_env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with psycopg.connect(target_dsn) as conn:
                assert conn.execute("SELECT count(*) FROM leagues").fetchone()[0] == 2
                assert conn.execute("SELECT count(*) FROM memberships").fetchone()[0] == 2
                assert conn.execute("SELECT data FROM snapshots").fetchone()[0] == {
                    "isSample": True, "label": "backup rehearsal"}
                assert conn.execute("SELECT relrowsecurity FROM pg_class WHERE oid = 'leagues'::regclass").fetchone()[0]
                assert conn.execute("SELECT count(*) FROM pg_policies WHERE tablename = 'leagues' "
                                    "AND policyname IN ('leagues_read', 'leagues_owner_update')").fetchone()[0] == 2
            # Verify the original sample source remains present after the restore.
            with psycopg.connect(source_dsn) as conn:
                assert conn.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 1
        finally:
            for name in reversed(created):
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
