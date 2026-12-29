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


def test_refuses_database_without_demo_suffix(demo, monkeypatch):
    dsn = os.environ["MUSEUM_SERVICE_TEST_DSN"]
    monkeypatch.setenv("MUSEUM_SERVICE_DATABASE_URL", make_conninfo(dsn, dbname="postgres"))
    with pytest.raises(RuntimeError, match="dedicated database"):
        database.connect()
