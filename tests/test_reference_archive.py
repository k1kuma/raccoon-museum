"""The sample archive contract is independent of the statistics and refresh worker."""
from museum_service.reference_archive import sample_history


def test_sample_history_is_finalized_and_fictional():
    data = sample_history()
    assert set(data) == {"schemaVersion", "isSample", "seasons"}
    assert data["schemaVersion"] == 1
    assert data["isSample"] is True
    assert [season["year"] for season in data["seasons"]] == [2024, 2025]
    for season in data["seasons"]:
        assert set(season) == {"year", "champion", "runnerUp"}
        assert season["champion"].startswith("Sample Team ")
        assert season["runnerUp"].startswith("Sample Team ")
    data["seasons"].clear()
    assert len(sample_history()["seasons"]) == 2


def test_provisioning_assigns_owner_only_on_first_insert(monkeypatch):
    from unittest.mock import MagicMock
    from museum_service import reference_archive

    connection = MagicMock()
    connection.__enter__.return_value = connection
    monkeypatch.setattr(reference_archive, "connect", lambda: connection)
    connection.execute.return_value.fetchone.return_value = {"id": 42}
    assert reference_archive.provision_reference() is True
    assert connection.execute.call_count == 2
    assert connection.execute.call_args.args[1] == (reference_archive.REFERENCE_OWNER, 42)

    connection.reset_mock()
    connection.execute.return_value.fetchone.return_value = None
    assert reference_archive.provision_reference() is False
    assert connection.execute.call_count == 1


def test_archive_routes_require_credentials_before_database_access(monkeypatch):
    from fastapi.testclient import TestClient
    from museum_service import api

    monkeypatch.setenv("MUSEUM_DEMO_TOKENS", '{"sample-reference-token-1234567890":"reference-archive-owner"}')

    def no_database():
        raise AssertionError("Unauthenticated requests must not reach the database")

    monkeypatch.setattr(api, "connect", no_database)
    with TestClient(api.app) as client:
        for path in ("/archives", "/archives/raccoons-reference"):
            assert client.get(path).status_code == 401
            assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
