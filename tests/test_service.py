"""Integration tests run only against an explicitly configured test database."""
import os
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from museum_service import api, database, worker


@pytest.fixture
def demo(monkeypatch):
    dsn = os.environ.get("MUSEUM_SERVICE_TEST_DSN")
    if not dsn:
        pytest.skip("Set MUSEUM_SERVICE_TEST_DSN to a dedicated museum_test_demo database")
    schema = "museum_test_" + uuid.uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == "museum_test_demo"
        conn.execute(sql.SQL("CREATE SCHEMA {} ").format(sql.Identifier(schema)))
    scoped_dsn = make_conninfo(dsn, options=f"-c search_path={schema}")
    monkeypatch.setenv("MUSEUM_SERVICE_DATABASE_URL", scoped_dsn)
    monkeypatch.setenv("MUSEUM_DEMO_TOKENS", '{"sample-token-one-1234567890": "demo-owner-one", '
                                              '"sample-token-two-1234567890": "demo-owner-two"}')
    role = "demo_reader_" + uuid.uuid4().hex
    writer_role = "demo_writer_" + uuid.uuid4().hex
    password = uuid.uuid4().hex
    try:
        database.initialize()
        database.seed_demo()
        with psycopg.connect(scoped_dsn) as conn:
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}")
                         .format(sql.Identifier(role), sql.Literal(password)))
            conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(role)))
            conn.execute(sql.SQL("GRANT SELECT ON leagues, memberships, league_owners, refresh_jobs, snapshots TO {}").format(sql.Identifier(role)))
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}")
                         .format(sql.Identifier(writer_role), sql.Literal(password)))
            conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(writer_role)))
            conn.execute(sql.SQL("GRANT SELECT ON leagues, memberships, league_owners, refresh_jobs TO {}").format(sql.Identifier(writer_role)))
            conn.execute(sql.SQL("GRANT UPDATE (include_consolation) ON leagues TO {}").format(sql.Identifier(writer_role)))
            conn.execute(sql.SQL("GRANT INSERT (subject, league_id, role), DELETE ON memberships TO {}").format(sql.Identifier(writer_role)))
            conn.execute(sql.SQL("GRANT INSERT (league_id) ON refresh_jobs TO {}").format(sql.Identifier(writer_role)))
            conn.execute(sql.SQL("GRANT INSERT (league_id, actor, action, target) ON demo_audit_events TO {}").format(sql.Identifier(writer_role)))
            conn.execute(sql.SQL("GRANT USAGE ON SEQUENCE refresh_jobs_id_seq, demo_audit_events_id_seq TO {}").format(sql.Identifier(writer_role)))
        monkeypatch.setenv("MUSEUM_LEAGUE_READER_DATABASE_URL", make_conninfo(scoped_dsn, user=role, password=password))
        monkeypatch.setenv("MUSEUM_LEAGUE_WRITER_DATABASE_URL", make_conninfo(scoped_dsn, user=writer_role, password=password))
        yield TestClient(api.app)
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
            conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
            conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(writer_role)))


def test_two_leagues_refresh_and_access_isolation(demo, monkeypatch):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    assert demo.get("/leagues").status_code == 401
    assert [league["slug"] for league in demo.get("/leagues", headers=one).json()] == ["demo-one"]
    assert [league["slug"] for league in demo.get("/leagues", headers=two).json()] == ["demo-two"]
    for path in ("/leagues/demo-two", "/leagues/demo-two/jobs", "/leagues/demo-two/snapshot"):
        assert demo.get(path, headers=one).status_code == 404
    assert demo.post("/leagues/demo-two/refresh", headers=one).status_code == 404
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 409
    assert demo.post("/leagues/demo-two/refresh", headers=two).status_code == 202
    assert worker.process_one() and worker.process_one() and not worker.process_one()
    for headers, slug, name in ((one, "demo-one", "Demo League One"), (two, "demo-two", "Demo League Two")):
        assert demo.get(f"/leagues/{slug}/jobs", headers=headers).json()[0]["status"] == "succeeded"
        data = demo.get(f"/leagues/{slug}/snapshot", headers=headers).json()["data"]
        assert data["meta"]["leagueName"] == name and data["meta"]["isSample"]
    assert demo.get("/leagues/demo-one/snapshot", headers=two).status_code == 404

    # A failed later refresh must leave the previous snapshot readable.
    def fail(_job):
        raise RuntimeError("not stored in the job log")
    monkeypatch.setattr(worker, "generate_sample", fail)
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    assert worker.process_one()
    assert demo.get("/leagues/demo-one/jobs", headers=one).json()[0]["status"] == "failed"
    assert demo.get("/leagues/demo-one/snapshot", headers=one).json()["data"]["meta"]["leagueName"] == "Demo League One"


def test_workers_claim_separate_jobs(demo):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    assert demo.post("/leagues/demo-two/refresh", headers=two).status_code == 202
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = list(pool.map(lambda _: worker.claim_job(), range(2)))
    assert {job["slug"] for job in jobs} == {"demo-one", "demo-two"}
    assert worker.claim_job() is None


def test_sample_onboarding_creates_owned_league_and_queues_first_refresh(demo):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    request = {"slug": "sample-new", "name": " New Sample "}
    assert demo.post("/demo/leagues", json=request).status_code == 401
    result = demo.post("/demo/leagues", json=request, headers=one)
    assert result.status_code == 201
    assert result.json()["league"] == {"slug": "sample-new", "name": "New Sample"}
    assert result.json()["sample"] is True and result.json()["job"]["status"] == "queued"
    assert demo.post("/demo/leagues", json=request, headers=two).status_code == 409
    assert demo.post("/demo/leagues", json={**request, "league_id": "705220"}, headers=one).status_code == 422
    assert demo.post("/demo/leagues", json={"slug": "../bad", "name": "Bad"}, headers=one).status_code == 422
    assert demo.post("/demo/leagues", json={"slug": "empty", "name": "  "}, headers=one).status_code == 422
    assert demo.get("/leagues/sample-new", headers=two).status_code == 404
    assert demo.get("/leagues/sample-new/jobs", headers=two).status_code == 404
    assert worker.process_one()
    assert demo.get("/leagues/sample-new/jobs", headers=one).json()[0]["status"] == "succeeded"
    assert demo.get("/leagues/sample-new/snapshot", headers=one).json()["data"]["meta"]["leagueName"] == "New Sample"
    assert demo.get("/leagues/sample-new/snapshot", headers=two).status_code == 404


def test_demo_selection_and_format_guards(demo):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    page = demo.get("/demo/onboarding")
    assert page.status_code == 200 and "fictional leagues" in page.text
    assert demo.post("/demo/leagues", json={"slug": "more", "name": "More sample"}, headers=one).status_code == 201
    leagues = demo.get("/leagues", headers=one).json()
    assert [league["slug"] for league in leagues] == ["demo-one", "more"]
    assert all((league["sport"], league["scoring_type"]) == ("football", "head_to_head_points") for league in leagues)
    assert demo.get("/leagues/more", headers=one).json()["sport"] == "football"
    assert demo.get("/leagues/more", headers=two).status_code == 404
    for sport, scoring in (("baseball", "head_to_head_points"), ("football", "rotisserie"), ("cricket", "head_to_head_points")):
        response = demo.post("/demo/leagues", json={"slug": "unsupported", "name": "Unsupported", "sport": sport,
                                                    "scoring_type": scoring}, headers=one)
        assert response.status_code == 422
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM leagues WHERE slug = 'unsupported'").fetchone()["n"] == 0
        conn.execute("UPDATE leagues SET sport = 'hockey' WHERE slug = 'more'")
    assert worker.process_one()
    assert demo.get("/leagues/more/jobs", headers=one).json()[0]["status"] == "failed"
    assert demo.get("/leagues/more/snapshot", headers=one).status_code == 404


def test_sample_basketball_and_member_permissions(demo):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    result = demo.post("/demo/leagues", json={"slug": "hoops", "name": "Sample Hoops", "sport": "basketball"}, headers=one)
    assert result.status_code == 201
    assert demo.get("/leagues/hoops", headers=two).status_code == 404
    assert demo.post("/demo/leagues/hoops/members", json={"subject": "unknown"}, headers=one).status_code == 422
    assert demo.post("/demo/leagues/hoops/members", json={"subject": "demo-owner-two"}, headers=one).status_code == 201
    assert demo.post("/demo/leagues/hoops/members", json={"subject": "demo-owner-two"}, headers=one).status_code == 409
    assert demo.post("/demo/leagues/hoops/members", json={"subject": "demo-owner-one"}, headers=two).status_code == 403
    assert demo.post("/leagues/hoops/refresh", headers=two).status_code == 403
    assert worker.process_one()
    data = demo.get("/leagues/hoops/snapshot", headers=two).json()["data"]
    assert data["meta"]["sport"] == "basketball" and data["meta"]["isSample"]
    assert [(r["name"], r["wins"], r["ties"]) for r in data["standings"]] == [
        ("Sample Comets", 1, 0), ("Sample Foxes", 0, 1), ("Sample Bears", 0, 1), ("Sample Owls", 0, 0)]
    assert demo.put("/demo/leagues/hoops/settings", json={"include_consolation": True}, headers=two).status_code == 403
    assert demo.put("/demo/leagues/hoops/settings", json={"include_consolation": True}, headers=one).json()["refresh_required"]
    assert demo.get("/leagues/hoops/settings", headers=one).json()["include_consolation"] is True
    assert demo.get("/leagues/hoops/snapshot", headers=one).json()["data"]["meta"]["includeConsolation"] is False
    assert demo.post("/leagues/hoops/refresh", headers=one).status_code == 202
    assert worker.process_one()
    updated = demo.get("/leagues/hoops/snapshot", headers=one).json()["data"]
    assert updated["meta"]["includeConsolation"] is True
    assert next(r for r in updated["standings"] if r["team_id"] == "c")["wins"] == 1
    assert demo.delete("/demo/leagues/hoops/members/demo-owner-one", headers=one).status_code == 404
    assert demo.delete("/demo/leagues/hoops/members/demo-owner-two", headers=two).status_code == 403
    assert demo.delete("/demo/leagues/hoops/members/demo-owner-two", headers=one).status_code == 204
    assert demo.get("/leagues/hoops/snapshot", headers=two).status_code == 404
    with database.connect() as conn:
        events = conn.execute("SELECT action FROM demo_audit_events ORDER BY id").fetchall()
        assert [e["action"] for e in events] == ["league_created", "viewer_added", "settings_updated", "refresh_requested", "viewer_removed"]


def test_expired_worker_cannot_publish_and_attempts_are_bounded(demo, monkeypatch):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    calls = []

    def racing_build(job):
        calls.append(job["lease_token"])
        if len(calls) == 1:
            with database.connect() as conn:
                conn.execute("UPDATE refresh_jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job["id"],))
            assert worker.process_one()
            return {"result": "stale"}
        return {"result": "current"}

    monkeypatch.setattr(worker, "generate_sample", racing_build)
    assert worker.process_one()
    assert len(calls) == 2 and calls[0] != calls[1]
    assert demo.get("/leagues/demo-one/snapshot", headers=one).json()["data"] == {"result": "current"}
    assert demo.get("/leagues/demo-one/jobs", headers=one).json()[0]["attempts"] == 2
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    for _ in range(worker.MAX_ATTEMPTS):
        assert worker.claim_job()
        with database.connect() as conn:
            conn.execute("UPDATE refresh_jobs SET lease_expires_at = now() - interval '1 second' WHERE status = 'running'")
    assert worker.claim_job() is None
    assert demo.get("/leagues/demo-one/jobs", headers=one).json()[0]["error"] == "LeaseExpired"
    assert demo.get("/leagues/demo-one/snapshot", headers=one).json()["data"] == {"result": "current"}


def test_heartbeat_and_bounded_transient_retries(demo, monkeypatch):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    job = worker.claim_job()
    assert worker.heartbeat(job)
    with database.connect() as conn:
        conn.execute("UPDATE refresh_jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job["id"],))
    assert not worker.heartbeat(job)
    def transient(_job):
        raise worker.RetryableRefreshError("private message is not stored")
    monkeypatch.setattr(worker, "generate_sample", transient)
    assert worker.process_one()
    state = demo.get("/leagues/demo-one/jobs", headers=one).json()[0]
    assert state["status"] == "queued" and state["attempts"] == 2 and state["error"] == "RetryableRefreshError"
    assert worker.claim_job() is None  # Retry is delayed.
    with database.connect() as conn:
        conn.execute("UPDATE refresh_jobs SET available_at = now() - interval '1 second' WHERE id = %s", (job["id"],))
    assert worker.process_one()
    assert demo.get("/leagues/demo-one/jobs", headers=one).json()[0]["status"] == "failed"


def test_worker_process_crash_is_recovered_and_reported(demo, monkeypatch):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    assert demo.get("/leagues/demo-one/health", headers=one).json()["state"] == "not_started"
    assert demo.get("/leagues/demo-one/health", headers=two).status_code == 404
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    assert demo.get("/leagues/demo-one/health", headers=one).json()["state"] == "waiting"
    # The child exits abruptly after the claim transaction commits.
    result = subprocess.run([sys.executable, "-c", "import os; from museum_service.worker import claim_job; "
                             "assert claim_job(); os._exit(9)"], timeout=15, check=False)
    assert result.returncode == 9
    assert demo.get("/leagues/demo-one/health", headers=one).json()["state"] == "running"
    with database.connect() as conn:
        conn.execute("UPDATE refresh_jobs SET lease_expires_at = now() - interval '1 second' WHERE status = 'running'")
    assert demo.get("/leagues/demo-one/health", headers=one).json()["state"] == "stalled"
    monkeypatch.setattr(worker, "generate_sample", lambda job: {"isSample": True, "league": job["slug"]})
    assert worker.process_one()
    status = demo.get("/leagues/demo-one/health", headers=one).json()
    assert status["state"] == "healthy" and status["latest_job"]["attempts"] == 2
    assert status["snapshot_generated_at"] is not None


@pytest.mark.parametrize("sport, scoring", [("basketball", "head_to_head_categories"),
                                              ("baseball", "rotisserie"), ("hockey", "head_to_head_categories")])
def test_synthetic_category_sports_are_isolated(demo, sport, scoring):
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    assert demo.post("/demo/leagues", json={"slug": "sample-sport", "name": "Sample Sport", "sport": sport,
                                            "scoring_type": scoring}, headers=one).status_code == 201
    assert worker.process_one()
    data = demo.get("/leagues/sample-sport/snapshot", headers=one).json()["data"]
    assert data["meta"]["isSample"] and data["meta"]["sport"] == sport and data["meta"]["scoringType"] == scoring
    assert len(data["standings"]) == 4
    assert demo.get("/leagues/sample-sport/snapshot", headers=two).status_code == 404


def test_league_reader_rls_enforces_membership(demo, monkeypatch):
    from museum_service.league_access import league_reader
    with database.connect() as conn:
        schema = conn.execute("SELECT current_schema() AS name").fetchone()["name"]
    role = "league_reader_" + uuid.uuid4().hex
    password = uuid.uuid4().hex
    dsn = os.environ["MUSEUM_SERVICE_DATABASE_URL"]
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    two = {"Authorization": "Bearer sample-token-two-1234567890"}
    assert demo.post("/leagues/demo-one/refresh", headers=one).status_code == 202
    assert demo.post("/leagues/demo-two/refresh", headers=two).status_code == 202
    monkeypatch.setattr(worker, "generate_sample", lambda job: {"league": job["slug"]})
    assert worker.process_one() and worker.process_one()
    with psycopg.connect(dsn) as conn:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}")
                     .format(sql.Identifier(role), sql.Literal(password)))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {} ").format(sql.Identifier(schema), sql.Identifier(role)))
        conn.execute(sql.SQL("GRANT SELECT ON leagues, memberships, league_owners, refresh_jobs, snapshots TO {} ").format(sql.Identifier(role)))
    try:
        monkeypatch.setenv("MUSEUM_LEAGUE_READER_DATABASE_URL", make_conninfo(dsn, user=role, password=password))
        with league_reader("demo-owner-one") as conn:
            assert [r["slug"] for r in conn.execute("SELECT slug FROM leagues")] == ["demo-one"]
            assert [r["subject"] for r in conn.execute("SELECT subject FROM memberships")] == ["demo-owner-one"]
            assert conn.execute("SELECT count(*) AS n FROM refresh_jobs").fetchone()["n"] == 1
            assert [r["data"]["league"] for r in conn.execute("SELECT data FROM snapshots")] == ["demo-one"]
        with psycopg.connect(make_conninfo(dsn, user=role, password=password)) as conn:
            assert conn.execute("SELECT count(*) FROM leagues").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 0
        assert demo.get("/leagues/demo-two", headers=one).status_code == 404
        assert demo.get("/leagues/demo-two/snapshot", headers=one).status_code == 404
        with database.connect() as conn:
            conn.execute("DELETE FROM memberships WHERE subject = 'demo-owner-one' AND league_id = "
                         "(SELECT id FROM leagues WHERE slug = 'demo-one')")
        assert demo.get("/leagues/demo-one", headers=one).status_code == 404
        monkeypatch.setenv("MUSEUM_LEAGUE_READER_DATABASE_URL", dsn)
        with pytest.raises(RuntimeError, match="restricted demo database role"):
            with league_reader("demo-owner-one"):
                pytest.fail("Privileged role must be rejected")
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("DROP OWNED BY {} ").format(sql.Identifier(role)))
            conn.execute(sql.SQL("DROP ROLE {} ").format(sql.Identifier(role)))


def test_restricted_writer_cannot_cross_leagues_or_change_owners(demo, monkeypatch):
    from museum_service.league_access import league_writer
    with database.connect() as conn:
        ids = {r["slug"]: r["id"] for r in conn.execute("SELECT id, slug FROM leagues")}
    with league_writer("demo-owner-one") as conn:
        assert conn.execute("UPDATE leagues SET include_consolation = true WHERE id = %s RETURNING id",
                            (ids["demo-two"],)).fetchone() is None
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with league_writer("demo-owner-one") as conn:
            conn.execute("INSERT INTO refresh_jobs (league_id) VALUES (%s)", (ids["demo-two"],))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with league_writer("demo-owner-one") as conn:
            conn.execute("INSERT INTO memberships (subject, league_id, role) VALUES (%s, %s, 'owner')",
                         ("demo-owner-two", ids["demo-one"]))
    with league_writer("demo-owner-one") as conn:
        assert conn.execute("DELETE FROM memberships WHERE subject = %s AND league_id = %s RETURNING subject",
                            ("demo-owner-one", ids["demo-one"])).fetchone() is None
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with league_writer("demo-owner-one") as conn:
            conn.execute("DELETE FROM demo_audit_events")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with league_writer("demo-owner-one") as conn:
            conn.execute("UPDATE leagues SET include_consolation = true WHERE id = %s", (ids["demo-one"],))
            conn.execute("INSERT INTO demo_audit_events (league_id, actor, action) VALUES (%s, %s, %s)",
                         (ids["demo-one"], "demo-owner-two", "forged"))
    with database.connect() as conn:
        assert conn.execute("SELECT include_consolation FROM leagues WHERE id = %s", (ids["demo-one"],)).fetchone()["include_consolation"] is False
    monkeypatch.setenv("MUSEUM_LEAGUE_WRITER_DATABASE_URL", os.environ["MUSEUM_SERVICE_DATABASE_URL"])
    with pytest.raises(RuntimeError, match="restricted demo database role"):
        with league_writer("demo-owner-one"):
            pytest.fail("Privileged role must be rejected")


def test_verified_identity_requires_membership_and_owner_for_sample_refresh(demo):
    from museum_service import league_api, league_identity
    subject = "idp:sample-verified-subject"
    league_api.app.dependency_overrides[league_identity.verified_league_read] = lambda: subject
    league_api.app.dependency_overrides[league_identity.verified_league_write] = lambda: subject
    try:
        with TestClient(league_api.app) as client:
            assert client.get("/leagues").json() == []
            assert client.get("/leagues/demo-one").status_code == 404
            assert client.post("/demo/leagues", json={}).status_code == 404
            with database.connect() as conn:
                conn.execute("INSERT INTO memberships (subject, league_id, role) "
                             "SELECT %s, id, 'viewer' FROM leagues WHERE slug = 'demo-one'", (subject,))
            assert client.get("/leagues/demo-one").status_code == 200
            assert client.get("/leagues/demo-two").status_code == 404
            assert client.post("/leagues/demo-one/refresh").status_code == 403
            with database.connect() as conn:
                conn.execute("UPDATE memberships SET role = 'owner' WHERE subject = %s", (subject,))
                conn.execute("INSERT INTO league_owners (subject, league_id) SELECT subject, league_id FROM memberships "
                             "WHERE subject = %s", (subject,))
            assert client.post("/leagues/demo-one/refresh").status_code == 202
            with database.connect() as conn:
                conn.execute("DELETE FROM memberships WHERE subject = %s", (subject,))
            assert client.get("/leagues/demo-one").status_code == 404
    finally:
        league_api.app.dependency_overrides.clear()


def test_existing_demo_leagues_gain_football_defaults(demo):
    with database.connect() as conn:
        conn.execute("ALTER TABLE leagues DROP COLUMN sport, DROP COLUMN scoring_type")
    database.initialize()
    database.initialize()
    one = {"Authorization": "Bearer sample-token-one-1234567890"}
    league = demo.get("/leagues/demo-one", headers=one).json()
    assert league == {"slug": "demo-one", "name": "Demo League One", "sport": "football",
                      "scoring_type": "head_to_head_points"}


def test_refuses_database_without_demo_suffix(demo, monkeypatch):
    dsn = os.environ["MUSEUM_SERVICE_TEST_DSN"]
    monkeypatch.setenv("MUSEUM_SERVICE_DATABASE_URL", make_conninfo(dsn, dbname="postgres"))
    with pytest.raises(RuntimeError, match="dedicated database"):
        database.connect()


def test_reference_archive_is_preprovisioned_read_only_and_isolated(demo, monkeypatch):
    from museum_service.reference_archive import provision_reference, REFERENCE_SLUG

    monkeypatch.setenv("MUSEUM_DEMO_TOKENS", '{"sample-reference-token-1234567890": "reference-archive-owner", '
                                             '"sample-token-two-1234567890": "demo-owner-two"}')
    owner = {"Authorization": "Bearer sample-reference-token-1234567890"}
    other = {"Authorization": "Bearer sample-token-two-1234567890"}
    path = f"/archives/{REFERENCE_SLUG}"
    assert demo.get(path, headers=owner).status_code == 404
    assert provision_reference() is True
    assert provision_reference() is False
    assert demo.get(path).status_code == 401
    assert demo.get(path, headers=other).status_code == 404
    assert demo.get("/archives", headers=other).json() == []
    assert demo.get("/archives", headers=owner).json() == [
        {"slug": REFERENCE_SLUG, "name": "Raccoons Reference (Sample)", "role": "owner"}
    ]
    data = demo.get(path, headers=owner).json()["data"]
    assert data["isSample"] is True and len(data["seasons"]) == 2
    assert demo.post(path, headers=owner).status_code == 405
    assert demo.post(f"/leagues/{REFERENCE_SLUG}/refresh", headers=owner).status_code == 404
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM refresh_jobs").fetchone()["n"] == 0
        conn.execute("DELETE FROM archive_memberships WHERE subject = 'reference-archive-owner'")
    assert provision_reference() is False
    assert demo.get(path, headers=owner).status_code == 404


def test_historical_import_round_trip_and_conflict(demo, monkeypatch, tmp_path):
    from museum import db
    from museum_service.historical_import import IMPORT_SLUG, extract_sample_history, import_sample_archive
    from museum_service.reference_archive import REFERENCE_SLUG, provision_reference, sample_history
    from test_historical_import import build_source

    monkeypatch.setenv("MUSEUM_DEMO_TOKENS", '{"sample-reference-token-1234567890": "reference-archive-owner", '
                                             '"sample-token-two-1234567890": "demo-owner-two"}')
    owner = {"Authorization": "Bearer sample-reference-token-1234567890"}
    other = {"Authorization": "Bearer sample-token-two-1234567890"}
    source = build_source(tmp_path / "history.sqlite")
    expected = extract_sample_history(source)
    assert provision_reference()
    assert import_sample_archive(source)
    assert not import_sample_archive(source)
    path = f"/archives/{IMPORT_SLUG}"
    assert demo.get(path, headers=owner).json()["data"] == expected
    assert demo.get(path, headers=other).status_code == 404
    assert demo.get(f"/archives/{REFERENCE_SLUG}", headers=owner).json()["data"] == sample_history()
    with db.connect(source) as conn:
        conn.execute("UPDATE teams SET name = 'Changed sample' WHERE season = 2024 AND final_rank = 1")
    with pytest.raises(ValueError, match="differs"):
        import_sample_archive(source)
    assert demo.get(path, headers=owner).json()["data"] == expected
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM refresh_jobs").fetchone()["n"] == 0
        conn.execute("DELETE FROM archive_memberships WHERE archive_id = "
                     "(SELECT id FROM archive_tenants WHERE slug = %s)", (IMPORT_SLUG,))
    with db.connect(source) as conn:
        conn.execute("UPDATE teams SET name = 'Sample 2024 Team 1' WHERE season = 2024 AND final_rank = 1")
    assert not import_sample_archive(source)
    assert demo.get(path, headers=owner).status_code == 404


def test_historical_import_rolls_back_on_membership_failure(demo, tmp_path):
    from museum_service.historical_import import IMPORT_SLUG, import_sample_archive
    from museum_service.reference_archive import REFERENCE_SLUG, provision_reference
    from test_historical_import import build_source
    source = build_source(tmp_path / "rollback.sqlite")
    assert provision_reference()
    with database.connect() as conn:
        before = conn.execute("SELECT historical_data FROM archive_tenants WHERE slug = %s", (REFERENCE_SLUG,)).fetchone()
        conn.execute("CREATE FUNCTION reject_sample_membership() RETURNS trigger LANGUAGE plpgsql AS $$ "
                     "BEGIN RAISE EXCEPTION 'synthetic failure'; END $$")
        conn.execute("CREATE TRIGGER reject_sample_membership BEFORE INSERT ON archive_memberships "
                     "FOR EACH ROW EXECUTE FUNCTION reject_sample_membership()")
    with pytest.raises(psycopg.Error):
        import_sample_archive(source)
    with database.connect() as conn:
        assert conn.execute("SELECT id FROM archive_tenants WHERE slug = %s", (IMPORT_SLUG,)).fetchone() is None
        assert conn.execute("SELECT historical_data FROM archive_tenants WHERE slug = %s", (REFERENCE_SLUG,)).fetchone() == before


def test_archive_v2_and_restricted_reader_rls(demo, monkeypatch, tmp_path):
    from museum_service.archive_access import archive_reader
    from museum_service.historical_import import IMPORT_SLUG, IMPORT_V2_SLUG, import_sample_archive, extract_sample_history
    from museum_service.reference_archive import REFERENCE_OWNER
    from test_historical_import import build_source

    source = build_source(tmp_path / "historical.sqlite")
    assert import_sample_archive(source)
    assert import_sample_archive(source, schema_version=2)
    assert not import_sample_archive(source, schema_version=2)
    with database.connect() as conn:
        schema = conn.execute("SELECT current_schema() AS name").fetchone()["name"]
        conn.execute("UPDATE archive_memberships SET subject = 'demo-owner-two', role = 'viewer' "
                     "WHERE archive_id = (SELECT id FROM archive_tenants WHERE slug = %s)", (IMPORT_V2_SLUG,))
    role = "archive_reader_" + uuid.uuid4().hex
    password = uuid.uuid4().hex
    dsn = os.environ["MUSEUM_SERVICE_DATABASE_URL"]
    with psycopg.connect(dsn) as conn:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}")
                     .format(sql.Identifier(role), sql.Literal(password)))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {} ").format(sql.Identifier(schema), sql.Identifier(role)))
        conn.execute(sql.SQL("GRANT SELECT ON archive_tenants, archive_memberships TO {} ").format(sql.Identifier(role)))
    try:
        reader_dsn = make_conninfo(dsn, user=role, password=password)
        monkeypatch.setenv("MUSEUM_ARCHIVE_READER_DATABASE_URL", reader_dsn)
        monkeypatch.setenv("MUSEUM_DEMO_TOKENS", '{"sample-reference-token-1234567890": "reference-archive-owner", '
                                                 '"sample-token-two-1234567890": "demo-owner-two"}')
        owner = {"Authorization": "Bearer sample-reference-token-1234567890"}
        viewer = {"Authorization": "Bearer sample-token-two-1234567890"}
        # The database itself applies isolation even if the query omits a tenant filter.
        with archive_reader(REFERENCE_OWNER) as conn:
            assert [r["slug"] for r in conn.execute("SELECT slug FROM archive_tenants")] == [IMPORT_SLUG]
        with archive_reader("demo-owner-two") as conn:
            assert [r["slug"] for r in conn.execute("SELECT slug FROM archive_tenants")] == [IMPORT_V2_SLUG]
            assert [r["role"] for r in conn.execute("SELECT role FROM archive_memberships")] == ["viewer"]
        with psycopg.connect(reader_dsn) as conn:
            assert conn.execute("SELECT count(*) FROM archive_tenants").fetchone()[0] == 0
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("DELETE FROM archive_tenants")
        assert demo.get(f"/archives/{IMPORT_V2_SLUG}", headers=owner).status_code == 404
        assert demo.get(f"/archives/{IMPORT_SLUG}", headers=viewer).status_code == 404
        response = demo.get(f"/archives/{IMPORT_V2_SLUG}", headers=viewer)
        assert response.status_code == 200
        assert response.json()["role"] == "viewer"
        assert response.json()["data"] == extract_sample_history(source, schema_version=2)
        assert demo.get("/archives", headers={**owner, "X-Role": "admin", "X-Subject": "demo-owner-two",
                                                  "Cookie": "visiting_as=demo-owner-two"}).json() == [
            {"slug": IMPORT_SLUG, "name": "Raccoons Reference Migration (Sample)", "role": "owner"}
        ]
        with database.connect() as conn:
            conn.execute("DELETE FROM archive_memberships WHERE subject = 'demo-owner-two'")
        assert demo.get(f"/archives/{IMPORT_V2_SLUG}", headers=viewer).status_code == 404
        # Rehearse an explicitly enrolled managed identity through the isolated app.
        from museum_service import archive_api, archive_identity
        identity_key = archive_identity.identity_subject("https://identity.example.test", "sample-account")
        with database.connect() as conn:
            conn.execute("INSERT INTO archive_memberships (subject, archive_id, role) "
                         "SELECT %s, id, 'viewer' FROM archive_tenants WHERE slug = %s", (identity_key, IMPORT_V2_SLUG))
        archive_api.app.dependency_overrides[archive_identity.verified_subject] = lambda: identity_key
        try:
            with TestClient(archive_api.app) as archive_client:
                assert archive_client.get(f"/archives/{IMPORT_V2_SLUG}").status_code == 200
                assert archive_client.get(f"/archives/{IMPORT_SLUG}").status_code == 404
                assert archive_client.post(f"/archives/{IMPORT_V2_SLUG}").status_code == 405
        finally:
            archive_api.app.dependency_overrides.clear()
        # Accidentally using the provisioning DSN as reader must fail closed.
        monkeypatch.setenv("MUSEUM_ARCHIVE_READER_DATABASE_URL", dsn)
        with pytest.raises(RuntimeError, match="restricted demo database role"):
            with archive_reader(REFERENCE_OWNER):
                pytest.fail("Privileged connection must not be used for archive reads")
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("DROP OWNED BY {} ").format(sql.Identifier(role)))
            conn.execute(sql.SQL("DROP ROLE {} ").format(sql.Identifier(role)))
