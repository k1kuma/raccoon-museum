"""Fictional basketball points standings, not a provider rules implementation."""
from decimal import Decimal


def standings(teams: dict[str, str], matchups: list[dict], *, include_consolation: bool = False) -> list[dict]:
    """Compute final matchups; this sample ranks by wins, then points for, then ID."""
    records = {team: {"team_id": team, "name": name, "wins": 0, "losses": 0, "ties": 0,
                      "points_for": Decimal("0")} for team, name in teams.items()}
    seen = set()
    for matchup in matchups:
        if matchup["status"] not in ("final", "in_progress", "scheduled"):
            raise ValueError("Unknown matchup status")
        if matchup["status"] != "final":
            continue
        if matchup.get("consolation", False) and not include_consolation:
            continue
        home, away, period = matchup["home"], matchup["away"], matchup["period"]
        if home == away or home not in records or away not in records:
            raise ValueError("Invalid matchup teams")
        if (period, home) in seen or (period, away) in seen:
            raise ValueError("Duplicate team in scoring period")
        seen.update(((period, home), (period, away)))
        home_score, away_score = Decimal(str(matchup["home_points"])), Decimal(str(matchup["away_points"]))
        if not home_score.is_finite() or not away_score.is_finite():
            raise ValueError("Invalid score")
        records[home]["points_for"] += home_score
        records[away]["points_for"] += away_score
        if home_score == away_score:
            records[home]["ties"] += 1
            records[away]["ties"] += 1
        else:
            winner, loser = (home, away) if home_score > away_score else (away, home)
            records[winner]["wins"] += 1
            records[loser]["losses"] += 1
    ranked = sorted(records.values(), key=lambda r: (-(r["wins"] + r["ties"] / 2), -r["points_for"], r["team_id"]))
    return [{**row, "rank": rank, "points_for": str(row["points_for"])} for rank, row in enumerate(ranked, 1)]


def build(name: str, *, include_consolation: bool = False) -> dict:
    teams = {"a": "Sample Comets", "b": "Sample Owls", "c": "Sample Foxes", "d": "Sample Bears"}
    games = [
        {"period": 1, "home": "a", "away": "b", "home_points": "420.5", "away_points": "401.0", "status": "final"},
        {"period": 1, "home": "c", "away": "d", "home_points": "390.0", "away_points": "390.0", "status": "final"},
        {"period": 2, "home": "a", "away": "c", "home_points": "110.0", "away_points": "105.0", "status": "in_progress"},
        {"period": 3, "home": "c", "away": "d", "home_points": "300.0", "away_points": "280.0", "status": "final", "consolation": True},
    ]
    past_games = [
        {"period": 1, "home": "a", "away": "c", "home_points": "390.0", "away_points": "385.0", "status": "final"},
        {"period": 1, "home": "b", "away": "d", "home_points": "400.0", "away_points": "375.0", "status": "final"},
    ]
    countable = [match for match in games if match["status"] == "final"
                 and (include_consolation or not match.get("consolation", False))]
    best = max(((Decimal(match[f"{side}_points"]), match[side], match["period"])
                for match in countable for side in ("home", "away")), key=lambda row: row[0])
    closest = min(countable, key=lambda match: abs(Decimal(match["home_points"]) - Decimal(match["away_points"])))
    return {"meta": {"leagueName": name, "isSample": True, "sport": "basketball", "scoringType": "head_to_head_points",
                     "scope": "illustrative fictional museum", "standingsRule": "wins plus half ties, points for, team ID",
                     "includeConsolation": include_consolation},
            "teams": teams, "standings": standings(teams, games, include_consolation=include_consolation), "matchups": games,
            "history": [{"season": 2025, "status": "final", "matchups": past_games,
                         "standings": standings(teams, past_games)}],
            "records": {"highestFinalScore": {"team_id": best[1], "points": str(best[0]), "period": best[2]},
                        "closestFinalMatchup": {"home": closest["home"], "away": closest["away"],
                                                "margin": str(abs(Decimal(closest["home_points"]) - Decimal(closest["away_points"]))),
                                                "period": closest["period"]}}}
