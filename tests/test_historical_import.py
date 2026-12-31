"""Historical migration contract tests using isolated SQLite records only."""
import hashlib
from pathlib import Path

import pytest

from museum import db
from museum_service.historical_import import extract_sample_history


def build_source(path: Path) -> Path:
    with db.connect(path) as conn:
        db.set_meta(conn, "is_sample", "1")
        for year, finished in ((2024, 1), (2025, 1), (2026, 0)):
            db.upsert(conn, "seasons", {"season": year, "league_key": f"sample-{year}",
                                        "num_teams": 3, "end_week": 17,
                                        "last_completed_week": 17 if finished else 8,
                                        "is_finished": finished})
            for rank in (1, 2, 3):
                db.upsert(conn, "teams", {"team_key": f"sample-{year}-{rank}", "season": year,
                                         "team_id": rank, "name": f"Sample {year} Team {rank}",
                                         "final_rank": rank, "manager_guid": "not exported"})
    return path


@pytest.fixture
def source(tmp_path):
    return build_source(tmp_path / "historical.sqlite")


def test_extract_only_finalized_historical_podiums(source):
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    assert extract_sample_history(source) == {"schemaVersion": 1, "isSample": True, "seasons": [
        {"year": 2024, "champion": "Sample 2024 Team 1", "runnerUp": "Sample 2024 Team 2"},
        {"year": 2025, "champion": "Sample 2025 Team 1", "runnerUp": "Sample 2025 Team 2"},
    ]}
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original


def test_progress_reports_validated_sample_seasons(source):
    progress = []
    extract_sample_history(source, schema_version=2, progress=lambda done, total: progress.append((done, total)))
    assert progress == [(1, 2), (2, 2)]


@pytest.mark.parametrize("sql", [
    "UPDATE meta SET value = '0' WHERE key = 'is_sample'",
    "DELETE FROM meta WHERE key = 'is_sample'",
    "UPDATE seasons SET is_finished = 0",
    "UPDATE seasons SET last_completed_week = 16 WHERE season = 2024",
    "UPDATE teams SET final_rank = 1 WHERE season = 2024",
    "DELETE FROM teams WHERE season = 2024 AND final_rank = 2",
    "UPDATE teams SET name = ' ' WHERE season = 2024 AND final_rank = 1",
])
def test_reject_invalid_or_non_sample_source(source, sql):
    with db.connect(source) as conn:
        conn.execute(sql)
    with pytest.raises(ValueError):
        extract_sample_history(source)


def test_missing_source_does_not_create_database(tmp_path):
    source = tmp_path / "missing.sqlite"
    with pytest.raises(FileNotFoundError):
        extract_sample_history(source)
    assert not source.exists()


def test_version_two_contains_complete_final_standings(source):
    data = extract_sample_history(source, schema_version=2)
    assert data["schemaVersion"] == 2
    assert len(data["seasons"]) == 2
    for season in data["seasons"]:
        assert season["standings"] == [
            {"rank": rank, "team": f"Sample {season['year']} Team {rank}"}
            for rank in (1, 2, 3)
        ]
        assert set(season) == {"year", "champion", "runnerUp", "standings"}
    with pytest.raises(ValueError, match="Unsupported"):
        extract_sample_history(source, schema_version=3)
    with db.connect(source) as conn:
        conn.execute("UPDATE teams SET name = NULL WHERE season = 2024 AND final_rank = 3")
    with pytest.raises(ValueError, match="names"):
        extract_sample_history(source, schema_version=2)
