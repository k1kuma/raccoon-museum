"""Build one featured matchup per week from scoreboard pairings and completed scores."""
from collections import defaultdict
from statistics import mean


def point_spread(a_scores, b_scores):
    """Return A's expected margin, rounded to a half point, from five completed games per side."""
    if len(a_scores) < 5 or len(b_scores) < 5:
        return None
    return round((mean(a_scores[-5:]) - mean(b_scores[-5:])) * 2) / 2


def point_total(a_scores, b_scores):
    """Return the expected combined score, rounded to a half point, from recent form."""
    if len(a_scores) < 5 or len(b_scores) < 5:
        return None
    return round((mean(a_scores[-5:]) + mean(b_scores[-5:])) * 2) / 2


def matchup_previews(museum, live, live_board=None):
    fixtures = defaultdict(dict)
    results = defaultdict(list)
    title_path = {}
    for row in museum.rows:
        week = (row["season"], row["week"])
        results[week].append(row)
        if row["opponent_key"] and row["opponent_points"] is not None:
            pair = tuple(sorted((row["team_key"], row["opponent_key"])))
            scores = (row["points"], row["opponent_points"])
            fixtures[week][pair] = scores if pair[0] == row["team_key"] else scores[::-1]
            on_title_path = row.get("game_type") == "playoff" and bool(row.get("title_path"))
            title_path[week, pair] = title_path.get((week, pair), True) and on_title_path

    live_title_pairs = set()
    if live_board:
        live_title_pairs = {tuple(sorted((game["a"]["manager"], game["b"]["manager"])))
                            for game in live_board["games"] if game.get("kind") == "playoff"
                            and game["a"].get("manager") and game["b"].get("manager")}

    if live:
        week = (live["season"], live["week"])
        for game in live["games"]:
            if len(game["teams"]) != 2:
                continue
            sides = sorted(game["teams"], key=lambda team: team["teamKey"])
            fixtures[week].setdefault(tuple(team["teamKey"] for team in sides), None)

    recent_scores = defaultdict(list)
    meetings = defaultdict(int)
    previews = []
    for season, week in sorted(fixtures.keys() | results.keys()):
        playoff_start = museum.seasons.get(season, {}).get("playoff_start_week")
        postseason = bool(playoff_start and week >= playoff_start) or any(
            row.get("game_type") in ("playoff", "consolation") for row in results[season, week])
        if live_board and (season, week) == (live_board["season"], live_board["week"]):
            postseason = postseason or any(game.get("kind") in ("playoff", "placement", "consolation")
                                           for game in live_board["games"])
        options = []
        for pair, scores in fixtures[season, week].items():
            managers = tuple(museum.mgr(key) for key in pair)
            if not all(managers) or managers[0] == managers[1]:
                continue
            if postseason:
                eligible = title_path.get(((season, week), pair), False)
                if scores is None and live_board and (season, week) == (live_board["season"], live_board["week"]):
                    eligible = tuple(sorted(managers)) in live_title_pairs
                if not eligible:
                    continue
            spread = point_spread(*(recent_scores[key] for key in pair))
            if spread is None:
                continue
            rivalry = tuple(sorted(managers))
            count = meetings[rivalry]
            options.append((count, pair, managers, spread, scores))

        if options:
            count, pair, managers, spread, scores = min(options, key=lambda option: (-option[0], option[1]))
            cover = None
            if scores is not None:
                adjusted_margin = round(scores[0] - scores[1] - spread, 2)
                cover = "push" if adjusted_margin == 0 else ("a" if adjusted_margin > 0 else "b")
            previews.append({
                "id": f"{season}-{week}-{'--'.join(managers)}",
                "season": season,
                "week": week,
                "teams": [
                    {"manager": manager, "name": museum.teams[key]["name"]}
                    for key, manager in zip(pair, managers)
                ],
                "meetings": count,
                "spread": spread,
                "scores": scores,
                "cover": cover,
            })

        for row in results[season, week]:
            recent_scores[row["team_key"]].append(row["points"])
        for pair, scores in fixtures[season, week].items():
            managers = [museum.mgr(key) for key in pair]
            if scores is not None and all(managers):
                meetings[tuple(sorted(managers))] += 1

    return previews
