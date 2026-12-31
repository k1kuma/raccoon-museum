"""No live identity provider is called: use HTTPX's mock transport."""
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

from museum_service import archive_api, archive_identity


@pytest.fixture
def identity(monkeypatch):
    for name, value in {
        "ISSUER": "https://identity.example.test", "AUDIENCE": "museum-archive",
        "INTROSPECTION_URL": "https://identity.example.test/introspect",
        "CLIENT_ID": "sample-client", "CLIENT_SECRET": "sample-secret",
    }.items():
        monkeypatch.setenv(f"MUSEUM_ARCHIVE_IDP_{name}", value)
    claims = {"active": True, "iss": "https://identity.example.test", "aud": "museum-archive",
              "sub": "sample-subject", "exp": int(time.time()) + 1000,
              "scope": "archive:read", "token_type": "Bearer"}
    requests = []
    original_client = httpx.Client

    def reply(request):
        requests.append(request)
        return httpx.Response(200, json=claims)

    monkeypatch.setattr(archive_identity.httpx, "Client", lambda **kwargs:
                        original_client(transport=httpx.MockTransport(reply), **kwargs))
    return claims, requests


def test_verified_identity_is_namespaced_and_not_profile_based(identity):
    claims, requests = identity
    subject = archive_identity.verified_subject("Bearer sample-token")
    assert subject == archive_identity.identity_subject(claims["iss"], claims["sub"])
    assert requests[0].method == "POST" and not requests[0].url.query
    assert b"token=sample-token" in requests[0].content
    claims["email"] = "changed@example.test"
    claims["role"] = "platform-admin"
    assert archive_identity.verified_subject("Bearer sample-token") == subject
    assert archive_identity.identity_subject("https://different.example.test", claims["sub"]) != subject


@pytest.mark.parametrize("change", [
    {"active": False}, {"active": 1}, {"iss": "https://other.example.test"}, {"aud": "other-api"},
    {"exp": 0}, {"exp": "9999999999"}, {"nbf": 9999999999}, {"sub": ""},
    {"scope": "profile"}, {"token_type": "ID"},
])
def test_reject_invalid_claims(identity, change):
    claims, _ = identity
    claims.update(change)
    with pytest.raises(HTTPException) as error:
        archive_identity.verified_subject("Bearer sample-token")
    assert error.value.status_code == 401


def test_archive_app_requires_configured_identity_and_reader(monkeypatch):
    # No integration credentials are present, and the standalone app exposes only read routes.
    monkeypatch.delenv("MUSEUM_ARCHIVE_IDP_ISSUER", raising=False)
    monkeypatch.delenv("MUSEUM_ARCHIVE_READER_DATABASE_URL", raising=False)
    with TestClient(archive_api.app) as client:
        assert client.get("/archives", headers={"Authorization": "Bearer demo-token"}).status_code == 503
        assert client.post("/demo/leagues", json={}).status_code == 404
        assert client.post("/leagues/sample/refresh").status_code == 404
    archive_api.app.dependency_overrides[archive_identity.verified_subject] = lambda: "idp:sample"
    try:
        with TestClient(archive_api.app) as client:
            assert client.get("/archives").status_code == 503
    finally:
        archive_api.app.dependency_overrides.clear()


def test_provider_failure_does_not_authorize(identity, monkeypatch):
    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("synthetic provider unavailable")
    monkeypatch.setattr(archive_identity.httpx, "Client", unavailable)
    with pytest.raises(HTTPException) as error:
        archive_identity.verified_subject("Bearer sample-token")
    assert error.value.status_code == 503


def test_league_identity_requires_its_own_configuration_and_scope(identity, monkeypatch):
    from museum_service.league_identity import verified_league_read, verified_league_write
    claims, _ = identity
    with pytest.raises(HTTPException) as error:
        verified_league_read("Bearer sample-token")
    assert error.value.status_code == 503
    for name in ("ISSUER", "AUDIENCE", "INTROSPECTION_URL", "CLIENT_ID", "CLIENT_SECRET"):
        monkeypatch.setenv(f"MUSEUM_LEAGUE_IDP_{name}", __import__("os").environ[f"MUSEUM_ARCHIVE_IDP_{name}"])
    with pytest.raises(HTTPException) as error:
        verified_league_read("Bearer sample-token")
    assert error.value.status_code == 401  # archive scope alone is not enough
    claims["scope"] = "league:read"
    assert verified_league_read("Bearer sample-token") == archive_identity.identity_subject(claims["iss"], claims["sub"])
    with pytest.raises(HTTPException) as error:
        verified_league_write("Bearer sample-token")
    assert error.value.status_code == 401
    claims["scope"] = "league:read league:write"
    assert verified_league_write("Bearer sample-token") == verified_league_read("Bearer sample-token")
