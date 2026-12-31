import pytest

from museum_service.sample_categories import category_winner, roto_standings


def test_category_directions_and_ties():
    assert category_winner({"goals": 4, "errors": 2, "ratio": ".5"}, {"goals": 2, "errors": 3, "ratio": ".5"},
                           {"goals": "high", "errors": "low", "ratio": "high"}) == (2, 0, 1)


def test_roto_ties_share_the_occupied_points():
    result = roto_standings({"a": {"points": 10}, "b": {"points": 10}, "c": {"points": 5}}, {"points": "high"})
    assert [(r["team_id"], r["roto_points"]) for r in result] == [("a", "2.5"), ("b", "2.5"), ("c", "1")]
    assert roto_standings({"a": {"errors": 1}, "b": {"errors": 2}}, {"errors": "low"})[0]["team_id"] == "a"


@pytest.mark.parametrize("value", [None, "NaN", "Infinity", "bad"])
def test_invalid_or_missing_category_cannot_be_ranked(value):
    with pytest.raises(ValueError):
        roto_standings({"a": {"x": value}}, {"x": "high"})
    with pytest.raises(ValueError):
        category_winner({}, {"x": 1}, {"x": "high"})
