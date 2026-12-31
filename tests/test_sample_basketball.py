import pytest

from museum_service.sample_basketball import build, standings


def test_only_final_scores_count_and_ties_are_preserved():
    teams = {"one": "One", "two": "Two"}
    matchups = [
        {"period": 1, "home": "one", "away": "two", "home_points": "80.50", "away_points": "80.50", "status": "final"},
        {"period": 2, "home": "one", "away": "two", "home_points": "999", "away_points": "0", "status": "in_progress"},
    ]
    result = standings(teams, matchups)
    assert [(r["ties"], r["points_for"]) for r in result] == [(1, "80.50"), (1, "80.50")]


@pytest.mark.parametrize("change", [{"away": "one"}, {"away": "missing"}, {"home_points": "NaN"}])
def test_invalid_final_matchup_fails(change):
    matchup = {"period": 1, "home": "one", "away": "two", "home_points": "1", "away_points": "2", "status": "final", **change}
    with pytest.raises(ValueError):
        standings({"one": "One", "two": "Two"}, [matchup])


def test_duplicate_team_in_period_is_rejected():
    matchup = {"period": 1, "home": "one", "away": "two", "home_points": "1", "away_points": "2", "status": "final"}
    with pytest.raises(ValueError, match="Duplicate"):
        standings({"one": "One", "two": "Two"}, [matchup, matchup])


def test_fictional_museum_uses_final_scores_for_records_and_history():
    result = build("Sample Hoops")
    assert result["meta"]["isSample"] is True
    assert result["history"][0]["season"] == 2025 and result["history"][0]["status"] == "final"
    assert result["records"]["highestFinalScore"] == {"team_id": "a", "points": "420.5", "period": 1}
    assert result["records"]["closestFinalMatchup"]["margin"] == "0.0"
    assert all(game["status"] == "final" for game in result["history"][0]["matchups"])
