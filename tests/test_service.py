"""Integration tests run only against an explicitly configured test database."""
import os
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
    try:
        database.initialize()
        database.seed_demo()
        yield TestClient(api.app)
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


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
    for sport, scoring in (("basketball", "head_to_head_points"), ("football", "rotisserie"), ("cricket", "head_to_head_points")):
        response = demo.post("/demo/leagues", json={"slug": "unsupported", "name": "Unsupported", "sport": sport,
                                                    "scoring_type": scoring}, headers=one)
        assert response.status_code == 422
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM leagues WHERE slug = 'unsupported'").fetchone()["n"] == 0
        conn.execute("UPDATE leagues SET sport = 'basketball' WHERE slug = 'more'")
    assert worker.process_one()
    assert demo.get("/leagues/more/jobs", headers=one).json()[0]["status"] == "failed"
    assert demo.get("/leagues/more/snapshot", headers=one).status_code == 404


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
