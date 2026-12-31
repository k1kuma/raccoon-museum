"""Illustrative category and rotisserie calculations over fictional league data."""
from decimal import Decimal, InvalidOperation


def _value(values: dict, category: str) -> Decimal:
    try:
        number = Decimal(str(values[category]))
    except (KeyError, InvalidOperation, TypeError):
        raise ValueError("A category value is missing or invalid") from None
    if not number.is_finite():
        raise ValueError("A category value is missing or invalid")
    return number


def category_winner(home: dict, away: dict, directions: dict[str, str]) -> tuple[int, int, int]:
    if not directions or any(direction not in ("high", "low") for direction in directions.values()):
        raise ValueError("Category directions must be high or low")
    wins = losses = ties = 0
    for category, direction in directions.items():
        a, b = _value(home, category), _value(away, category)
        if a == b:
            ties += 1
        elif (a > b) == (direction == "high"):
            wins += 1
        else:
            losses += 1
    return wins, losses, ties


def roto_standings(teams: dict[str, dict], directions: dict[str, str]) -> list[dict]:
    if not teams or not directions or any(d not in ("high", "low") for d in directions.values()):
        raise ValueError("Teams and valid category directions are required")
    points = {team: Decimal(0) for team in teams}
    for category, direction in directions.items():
        values = {team: _value(stats, category) for team, stats in teams.items()}
        for team, value in values.items():
            # Each tied team receives the average of the occupied points positions.
            below = sum(other < value if direction == "high" else other > value for other in values.values())
            equal = sum(other == value for other in values.values())
            points[team] += Decimal(below + 1) + Decimal(equal - 1) / 2
    ordered = sorted(points, key=lambda team: (-points[team], team))
    return [{"team_id": team, "roto_points": str(points[team])} for team in ordered]


def build(name: str, sport: str, scoring_type: str) -> dict:
    # These invented categories and values are model fixtures, not Yahoo scoring rules.
    directions = {"sample_positive": "high", "sample_negative": "low", "sample_ratio": "high"}
    teams = {"a": {"sample_positive": 10, "sample_negative": 3, "sample_ratio": "0.75"},
             "b": {"sample_positive": 8, "sample_negative": 2, "sample_ratio": "0.75"},
             "c": {"sample_positive": 6, "sample_negative": 4, "sample_ratio": "0.50"},
             "d": {"sample_positive": 9, "sample_negative": 5, "sample_ratio": "0.60"}}
    meta = {"leagueName": name, "isSample": True, "sport": sport, "scoringType": scoring_type,
            "scope": "invented category scoring example; not provider rules", "categoryDirections": directions}
    if scoring_type == "rotisserie":
        return {"meta": meta, "standings": roto_standings(teams, directions), "season_totals": teams}
    matchups = []
    records = {team: {"team_id": team, "wins": 0, "losses": 0, "ties": 0} for team in teams}
    for home, away in (("a", "b"), ("c", "d")):
        wins, losses, ties = category_winner(teams[home], teams[away], directions)
        if wins == losses:
            records[home]["ties"] += 1
            records[away]["ties"] += 1
        else:
            winner, loser = (home, away) if wins > losses else (away, home)
            records[winner]["wins"] += 1
            records[loser]["losses"] += 1
        matchups.append({"period": 1, "status": "final", "home": home, "away": away,
                         "home_categories": teams[home], "away_categories": teams[away],
                         "home_category_wins": wins, "away_category_wins": losses, "category_ties": ties})
    meta["standingsRule"] = "one matchup win, half a win for a tie; team ID breaks ties"
    ranked = sorted(records.values(), key=lambda r: (-(r["wins"] * 2 + r["ties"]), r["team_id"]))
    return {"meta": meta, "matchups": matchups, "standings": ranked}
