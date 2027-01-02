import json
from datetime import date
from types import SimpleNamespace

from museum import db, ingest, lineup, preview, sample, stats


def test_named_leagues_isolate_databases_and_generated_output(tmp_path):
    from museum import config

    contexts = []
    for slug, name, league_id in [("one", "First League", "101"), ("two", "Second League", "202")]:
        folder = tmp_path / "leagues" / slug
        folder.mkdir(parents=True)
        (folder / "league.yaml").write_text(f"name: {name}\nleague_id: '{league_id}'\nseasons:\n  2026: '{league_id}'\n")
        ctx = config.league_context(slug, data_dir=tmp_path)
        contexts.append(ctx)
        sample.generate(ctx.sample_database, today=date(2026, 11, 14))
        stats.build(ctx.sample_database, ctx.output, league=ctx)

    first, second = contexts
    assert first.database != second.database and first.logos != second.logos and first.live != second.live
    assert first.output != second.output and first.managers != second.managers
    assert json.loads((first.output / "meta.json").read_text())["leagueName"] == "First League"
    assert json.loads((second.output / "meta.json").read_text())["leagueName"] == "Second League"
    assert json.loads((second.output / "meta.json").read_text())["leagueUrl"].endswith("/202")
    assert not (tmp_path / "league.sqlite").exists()


def test_league_context_rejects_unknown_and_unsafe_slugs(tmp_path):
    import pytest
    from museum import config

    for slug in ("../raccoons", "Unknown", "missing"):
        with pytest.raises(ValueError):
            config.league_context(slug, data_dir=tmp_path)


def test_named_league_cli_uses_its_own_paths_and_skips_legacy_dotenv(tmp_path, monkeypatch):
    import pytest
    from museum import __main__, config

    folder = tmp_path / "leagues" / "other"
    folder.mkdir(parents=True)
    (folder / "league.yaml").write_text("name: Other\nleague_id: '202'\nseasons:\n  2026: '202'\n")
    context = config.league_context("other", data_dir=tmp_path)
    monkeypatch.setattr(config, "league_context", lambda slug: context)
    monkeypatch.setattr(config, "load_dotenv", lambda: pytest.fail("must not load original league credentials"))
    monkeypatch.setenv("YAHOO_LEAGUE_ID", "705220")
    captured = []
    monkeypatch.setattr(ingest, "run", lambda args: captured.append(args) or 0)
    assert __main__.main(["ingest", "--league", "other"]) == 0
    assert captured[0].db == context.database
    assert captured[0].league_id == "202" and captured[0].live_out == context.live


def test_default_league_context_preserves_existing_output(tmp_path):
    from museum import config

    database = sample.generate(tmp_path / "sample.sqlite", today=date(2026, 11, 14))
    stats.build(database, tmp_path / "legacy", live_path=tmp_path / "missing.json")
    stats.build(database, tmp_path / "context", live_path=tmp_path / "missing.json", league=config.DEFAULT_LEAGUE)
    for path in (tmp_path / "legacy").glob("*.json"):
        old = json.loads(path.read_text())
        new = json.loads((tmp_path / "context" / path.name).read_text())
        if path.name == "meta.json":
            old.pop("generatedAt")
            new.pop("generatedAt")
        assert old == new, path.name


def test_refresh_isolates_leagues_and_preserves_data_on_import_failure(tmp_path, monkeypatch):
    from museum import config, refresh

    contexts = []
    for slug in ("one", "two"):
        folder = tmp_path / "leagues" / slug
        folder.mkdir(parents=True)
        (folder / "league.yaml").write_text(f"name: {slug}\nleague_id: '123'\nseasons:\n  2026: '123'\n")
        context = config.league_context(slug, data_dir=tmp_path)
        sample.generate(context.sample_database, today=date(2026, 11, 14))
        contexts.append(context)
    first, second = contexts
    args = SimpleNamespace(source="sample", delay=0, time_budget=1, full=False)
    assert refresh.run(first, args) == 0
    assert refresh.run(second, args) == 0
    assert json.loads((first.database.parent / "sample-generated" / "meta.json").read_text())["leagueName"] == "one"
    assert json.loads((second.database.parent / "sample-generated" / "meta.json").read_text())["leagueName"] == "two"
    assert not first.output.exists() and not first.database.exists()

    # An unsuccessful import may have committed to the staged database. It
    # must not alter the last published database or generated data.
    refresh._snapshot(first.sample_database, first.database)
    first.output.mkdir()
    (first.output / "marker.txt").write_text("published")
    (first.output / ".gitkeep").write_text("")
    before = first.database.read_bytes()

    def failed_import(import_args):
        conn = db.connect(import_args.db)
        conn.execute("UPDATE teams SET name = 'unpublished'")
        conn.commit()
        conn.close()
        assert import_args.strict is True
        return 1

    monkeypatch.setattr(ingest, "run", failed_import)
    args.source = "api"
    assert refresh.run(first, args) == 1
    assert first.database.read_bytes() == before
    assert (first.output / "marker.txt").read_text() == "published"
    assert "FAILED source=api" in (first.database.parent / "logs" / "refresh.log").read_text()
    assert "FAILED" not in (second.database.parent / "logs" / "refresh.log").read_text()

    def successful_import(import_args):
        conn = db.connect(import_args.db)
        conn.execute("UPDATE teams SET name = 'updated'")
        conn.commit()
        conn.close()
        return 0

    def generated(_database, output, **_kwargs):
        output.mkdir(exist_ok=True)
        (output / "marker.txt").write_text("updated")

    monkeypatch.setattr(ingest, "run", successful_import)
    monkeypatch.setattr(stats, "build", generated)
    assert refresh.run(first, args) == 0
    assert (first.output / "marker.txt").read_text() == "updated"
    assert (first.output / ".gitkeep").exists()
    with db.connect(first.database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM teams WHERE name != 'updated'").fetchone()[0] == 0

    published = first.database.read_bytes()
    def failed_statistics(*_args, **_kwargs):
        raise RuntimeError("generation failed")
    monkeypatch.setattr(stats, "build", failed_statistics)
    assert refresh.run(first, args) == 1
    assert first.database.read_bytes() == published
    assert (first.output / "marker.txt").read_text() == "updated"
    assert "stage=statistics" in (first.database.parent / "logs" / "refresh.log").read_text()

    monkeypatch.setattr(stats, "build", generated)
    replace = refresh.os.replace
    def fail_database_publish(source, destination):
        if destination == first.database:
            raise OSError("disk error")
        return replace(source, destination)
    monkeypatch.setattr(refresh.os, "replace", fail_database_publish)
    assert refresh.run(first, args) == 1
    assert first.database.read_bytes() == published
    assert (first.output / "marker.txt").read_text() == "updated"
    assert "stage=publish" in (first.database.parent / "logs" / "refresh.log").read_text()


def test_strict_ingest_reports_season_errors_without_changing_legacy_behavior(tmp_path, monkeypatch):
    class FakeYahoo:
        def __init__(self, **_kwargs):
            self.calls = 0

    monkeypatch.setattr(ingest, "Yahoo", FakeYahoo)
    monkeypatch.setattr(ingest, "discover_chain", lambda *_args: [("123", "1", {"season": 2026})])
    def fail_season(*_args):
        raise RuntimeError("unavailable")
    monkeypatch.setattr(ingest, "ingest_season", fail_season)
    args = SimpleNamespace(db=tmp_path / "test.sqlite", league_id="123", delay=0, time_budget=1,
                           season=None, full=False, strict=True)
    assert ingest.run(args) == 1
    args.strict = False
    assert ingest.run(args) == 0


def test_optimal_lineup_uses_flex_and_ignores_ir():
    slots = ["QB", "RB", "WR", "W/R/T"]
    players = [
        {"primary_position": "QB", "selected_position": "QB", "points": 20},
        {"primary_position": "RB", "selected_position": "RB", "points": 5},
        {"primary_position": "RB", "selected_position": "BN", "points": 15},
        {"primary_position": "WR", "selected_position": "WR", "points": 10},
        {"primary_position": "TE", "selected_position": "W/R/T", "points": 2},
        {"primary_position": "WR", "selected_position": "IR", "points": 40},
    ]
    # QB 20 + RB 15 + WR 10 + FLEX (RB 5) = 50
    assert lineup.optimal_points(slots, players) == 50


def test_as_list_unwraps_yahoo_shapes():
    assert ingest.as_list([{"team": {"a": 1}}, {"team": {"a": 2}}], "team") == [{"a": 1}, {"a": 2}]
    assert ingest.as_list({"position": "WR"}, "position") == ["WR"]
    assert ingest.as_list({"a": 1}, "team") == [{"a": 1}]
    assert ingest.as_list(None, "team") == []


def test_ticker_odds_use_recent_scores():
    a = [100, 110, 120, 130, 140]
    b = [90, 100, 110, 120, 130]
    assert preview.point_spread(a, b) == 10
    assert preview.point_total(a, b) == 230
    assert preview.point_total(a[:4], b) is None

def test_live_snapshot_from_api_matchups():
    matchups = [{"matchup": {"status": "midevent", "teams": {"team": [
        {"team_key": "470.l.705220.t.3", "team_id": "3", "team_points": {"total": "91.4"},
         "team_projected_points": {"total": "110.2"}},
        {"team_key": "470.l.705220.t.4", "team_id": "4", "team_points": {"total": "88.1"},
         "team_projected_points": {"total": "99.9"}},
    ]}}}]
    snapshot = ingest.live_snapshot_from_matchups(matchups, 2026, 12, "705220")
    assert snapshot["season"] == 2026 and snapshot["week"] == 12 and not snapshot["final"]
    assert snapshot["games"][0]["teams"] == [
        {"teamKey": "2026.l.705220.t.3", "points": 91.4, "projected": 110.2},
        {"teamKey": "2026.l.705220.t.4", "points": 88.1, "projected": 99.9},
    ]


def test_run_live_writes_api_snapshot(monkeypatch, tmp_path):
    class FakeYahoo:
        def __init__(self, **_kwargs):
            pass

        def call(self, _league_id, _game_id, method, *args):
            if method == "get_league_metadata":
                return {"season": "2026", "current_week": "13", "game_id": "470"}
            assert method == "get_league_matchups_by_week" and args == (13,)
            return {"matchup": {"status": "preevent", "teams": {"team": [
                {"team_id": "3", "team_points": {"total": "0"}},
                {"team_id": "4", "team_points": {"total": "0"}},
            ]}}}

    monkeypatch.setattr(ingest, "Yahoo", FakeYahoo)
    out = tmp_path / "live.json"
    assert ingest.run_live(SimpleNamespace(delay=0, time_budget=1, league_id="705220", live_out=out)) == 0
    assert json.loads(out.read_text())["games"][0]["teams"][0]["teamKey"] == "2026.l.705220.t.3"


def test_api_team_keys_merge_into_scraper_keys(tmp_path):
    conn = db.connect(tmp_path / "league.sqlite")
    api_keys = ["470.l.705220.t.1", "470.l.705220.t.2"]
    for tid, key in enumerate(api_keys, start=1):
        db.upsert(conn, "teams", {"team_key": f"2026.l.705220.t.{tid}", "season": 2026,
                                   "team_id": tid, "name": f"T{tid}", "manager_guid": f"real-{tid}"})
        db.upsert(conn, "teams", {"team_key": key, "season": 2026, "team_id": tid, "name": f"T{tid}"})
    db.upsert(conn, "matchups", {"season": 2026, "week": 12, "matchup_idx": 0,
                                  "team_key": api_keys[0], "opponent_key": api_keys[1]})
    db.upsert(conn, "matchups", {"season": 2026, "week": 12, "matchup_idx": 0,
                                  "team_key": api_keys[1], "opponent_key": api_keys[0]})

    ingest.normalize_season_team_keys(conn, 2026, "705220")
    assert [r[0] for r in conn.execute("SELECT team_key FROM teams ORDER BY team_id")] == [
        "2026.l.705220.t.1", "2026.l.705220.t.2"]
    assert [r[0] for r in conn.execute("SELECT manager_guid FROM teams ORDER BY team_id")] == ["real-1", "real-2"]
    assert [tuple(r) for r in conn.execute("SELECT team_key, opponent_key FROM matchups ORDER BY team_key")] == [
        ("2026.l.705220.t.1", "2026.l.705220.t.2"),
        ("2026.l.705220.t.2", "2026.l.705220.t.1"),
    ]


def test_hidden_api_manager_recovers_prior_visible_identity(tmp_path):
    conn = db.connect(tmp_path / "league.sqlite")
    db.upsert(conn, "teams", {"team_key": "2025.l.1.t.3", "season": 2025, "team_id": 3,
                               "name": "Roomba Raiders", "manager_guid": "matt-guid", "manager_nickname": "Matt"})
    db.upsert(conn, "teams", {"team_key": "2026.l.705220.t.3", "season": 2026, "team_id": 3,
                               "name": "Roomba Raiders", "manager_guid": "--hidden--", "manager_nickname": "Matt"})
    ingest.normalize_season_team_keys(conn, 2026, "705220")
    assert conn.execute("SELECT manager_guid FROM teams WHERE season=2026").fetchone()[0] == "matt-guid"


def test_sample_to_stats_end_to_end(tmp_path):
    db_path = sample.generate(tmp_path / "s.sqlite", today=date(2026, 11, 14))
    out = tmp_path / "out"
    stats.build(db_path, out)
    meta = json.loads((out / "meta.json").read_text())
    assert meta["isSample"] is True
    assert meta["latest"] == {"season": 2026, "week": 9}
    records = json.loads((out / "records.json").read_text())
    shame = json.loads((out / "shame.json").read_text())
    for cat in records + shame:
        assert cat["slug"] and cat["entries"], cat["slug"]
        assert all(e["caption"] for e in cat["entries"])
    managers = json.loads((out / "managers.json").read_text())
    ids = {m["id"] for m in managers}
    rivalries = json.loads((out / "rivalries.json").read_text())
    for key in rivalries:
        a, b = key.split("--")
        assert a < b and a in ids and b in ids
    champions = json.loads((out / "champions.json").read_text())
    assert len(champions["banners"]) == 12  # 2014-2025 finished
    lobby = json.loads((out / "lobby.json").read_text())
    assert lobby["predictorWindow"] == {"season": 2026, "opensOn": "2026-12-15", "closesOn": "2027-01-26"}


def test_game_type_comes_from_settings_and_seeds_not_yahoo_flags(tmp_path):
    import sqlite3
    db_path = sample.generate(tmp_path / "s.sqlite", today=date(2026, 11, 14))
    stats.build(db_path, tmp_path / "before")
    with sqlite3.connect(db_path) as conn:  # Yahoo flags every game from the playoff start week as a playoff game
        assert conn.execute("""UPDATE matchups SET is_playoffs = 1, is_consolation = 0 WHERE week >= (
            SELECT playoff_start_week FROM seasons s WHERE s.season = matchups.season)""").rowcount
    stats.build(db_path, tmp_path / "after")
    load = lambda d, f: json.loads((tmp_path / d / f).read_text())  # noqa: E731
    assert load("after", "managers.json") == load("before", "managers.json")
    shame = {c["slug"]: c for c in load("after", "shame.json")}
    assert shame["the-basement"] == {c["slug"]: c for c in load("before", "shame.json")}["the-basement"]
    assert shame["toilet-bowl"]["entries"] and shame["toilet-bowl"]["segment"] == "consolation"

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    museum = stats.Museum(conn, stats.load_config(stats.config.DATA_DIR / "sample_managers.yaml"))
    for r in museum.rows:
        s = museum.seasons[r["season"]]
        seeds = museum.teams[r["team_key"]]["playoff_seed"], museum.teams[r["opponent_key"]]["playoff_seed"]
        if r["week"] < s["playoff_start_week"]:
            assert r["game_type"] == "regular"
        elif all(seeds):
            expect = "playoff" if max(seeds) <= s["num_playoff_teams"] else "consolation"
            assert r["game_type"] == expect, (r["season"], r["week"], seeds)
    finished = [r for r in museum.games("playoffs") if museum.finished(r["season"])]
    assert finished and all(r["round_label"] for r in finished)
    assert {r["round_label"] for r in finished} >= {"Championship", "Semifinal", "3rd place"}
    records = {c["slug"]: c for c in load("after", "records.json")}
    playoff_weeks = {(r["season"], r["week"], r["manager"]) for r in museum.games("playoffs")}
    for e in records["highest-scores"]["segments"]["playoffs"]:
        assert (e["season"], e["week"], e["manager"]) in playoff_weeks
    for e in records["highest-scores"]["entries"]:
        assert e["week"] < museum.seasons[e["season"]]["playoff_start_week"]
    postseason_previews = [p for p in load("after", "lobby.json")["previews"]
                           if p["week"] >= museum.seasons[p["season"]]["playoff_start_week"]]
    assert {p["week"] for p in postseason_previews} >= {15, 16, 17}
    for p in postseason_previews:
        managers = {team["manager"] for team in p["teams"]}
        assert any(row["season"] == p["season"] and row["week"] == p["week"] and row["title_path"]
                   and {row["manager"], row["opponent"]} == managers for row in museum.rows)


def test_all_play_and_rivalry_split(tmp_path):
    db_path = sample.generate(tmp_path / "s.sqlite", today=date(2026, 11, 14))
    stats.build(db_path, tmp_path)
    managers = json.loads((tmp_path / "managers.json").read_text())
    for m in managers:
        c = m["career"]
        ap = c["allPlay"]
        if ap["pct"] is not None:
            assert 0 <= ap["pct"] <= 1
        assert c["playoffApps"] >= c["playoffByes"]
    rivalries = json.loads((tmp_path / "rivalries.json").read_text())
    for r in rivalries.values():
        assert r["meetings"] + r["playoff"]["meetings"] == r["totalMeetings"] == len(r["games"])
        assert r["aWins"] + r["bWins"] + r["ties"] == r["meetings"]


def test_week_marks_and_record_vs_median_and_average():
    # Even count: median is the mean of the middle two; skewed scores pull the average away from it.
    assert stats.week_marks([100, 90, 80, 70]) == (85, 85)
    assert stats.week_marks([150, 90, 80, 70]) == (85, 97.5)
    assert stats.week_marks([90, 80, 70]) == (80, 80)
    assert [stats.vs_mark(p, 85) for p in (100, 85, 70)] == ["W", "T", "L"]


def test_carry_share_concentration():
    c = stats.carry_share({"a": 60, "b": 20, "c": 10, "d": 10, "e": -4})
    assert c["total"] == 100  # negative scores count as zero, not as negative share
    assert c["top1"] == 0.6 and c["top3"] == 0.9
    assert c["hhi"] == round(0.36 + 0.04 + 0.01 + 0.01, 4)
    even = stats.carry_share({k: 10 for k in "abcde"})
    assert even["top1"] == 0.2 and even["effective"] == 5
    assert stats.carry_share({})["total"] == 0


def test_playoff_bracket_excludes_live_and_final_placement_games():
    standings = [{"manager": str(i), "team": str(i)} for i in range(1, 7)]
    rows = [
        {"season": 2026, "week": 15, "team_key": str(i), "opponent_key": str(j),
         "manager": str(i), "opponent": str(j), "title_path": True, "result": result,
         "points": 100, "opponent_points": 90, "round_label": "Quarterfinal"}
        for i, j, result in [(3, 6, "W"), (6, 3, "L"), (4, 5, "W"), (5, 4, "L")]
    ]
    museum = SimpleNamespace(latest={"season": 2026, "week": 15},
        seasons={2026: {"playoff_start_week": 15, "end_week": 17, "num_playoff_teams": 6}},
        games=lambda segment: rows, finished=lambda season: False, mgr=lambda key: key,
        round_name=lambda season, week: {15: "Quarterfinals", 16: "Semifinals", 17: "Championship week"}[week],
        playoff_picture=lambda standings: None)
    live = {"season": 2026, "week": 16, "games": [
        {"teams": [{"teamKey": a, "points": 0}, {"teamKey": b, "points": 0}]}
        for a, b in [("1", "4"), ("2", "3"), ("5", "6")]]}
    bracket = stats.Museum.playoff_bracket(museum, standings, live)
    assert {(g["a"], g["b"]) for g in bracket["rounds"][1]["games"]} == {("1", "4"), ("2", "3")}
    rows.append({"season": 2026, "week": 16, "team_key": "5", "opponent_key": "6",
                 "manager": "5", "opponent": "6", "title_path": False, "result": "W",
                 "points": 100, "opponent_points": 90, "round_label": "Placement"})
    bracket = stats.Museum.playoff_bracket(museum, standings)
    assert all(g["label"] != "Placement" for g in bracket["rounds"][1]["games"])
    # Until both quarterfinals are official, do not mistake a placement game for a semifinal.
    saved = rows[:]
    rows[:] = [row for row in saved if row["week"] != 15 or row["manager"] not in ("4", "5")]
    bracket = stats.Museum.playoff_bracket(museum, standings, live)
    assert not any(g.get("live") for g in bracket["rounds"][1]["games"])
    rows[:] = saved
    for a, b, result in [("1", "4", "W"), ("4", "1", "L"), ("2", "3", "W"), ("3", "2", "L")]:
        rows.append({"season": 2026, "week": 16, "team_key": a, "opponent_key": b,
                     "manager": a, "opponent": b, "title_path": True, "result": result,
                     "points": 100, "opponent_points": 90, "round_label": "Semifinal"})
    live["week"] = 17
    live["games"] = [{"teams": [{"teamKey": a, "points": 0}, {"teamKey": b, "points": 0}]}
                     for a, b in [("1", "2"), ("3", "4"), ("5", "6")]]
    bracket = stats.Museum.playoff_bracket(museum, standings, live)
    assert [(g["a"], g["b"]) for g in bracket["rounds"][2]["games"]] == [("1", "2")]


def test_live_scoreboard_orders_playoff_placement_and_consolation():
    from datetime import datetime, timezone
    teams = {str(i): {"season": 2026, "name": str(i), "team_id": i, "playoff_seed": i} for i in range(1, 9)}
    museum = SimpleNamespace(latest={"season": 2026, "week": 15}, rows=[], teams=teams, mgr=lambda key: key,
        seasons={2026: {"playoff_start_week": 15, "end_week": 17, "num_playoff_teams": 6}})
    live = {"season": 2026, "week": 16, "fetchedAt": datetime.now(timezone.utc).isoformat(),
            "games": [{"teams": [{"teamKey": a, "points": 0, "projected": None},
                                  {"teamKey": b, "points": 0, "projected": None}]}
                      for a, b in [("7", "8"), ("5", "6"), ("1", "4"), ("2", "3")]]}
    bracket = {"rounds": [{"week": 16, "games": [{"a": "1", "b": "4", "live": True},
                                                     {"a": "2", "b": "3", "live": True}]}]}
    board = stats.Museum.live_board(museum, live, bracket)
    assert [g["kind"] for g in board["games"]] == ["playoff", "playoff", "placement", "consolation"]
    museum.rows = [{"season": 2026, "week": 15, "manager": manager, "title_path": True,
                    "result": "L", "team_key": manager, "points": 90} for manager in ("5", "6")]
    board = stats.Museum.live_board(museum, live, bracket)
    assert board["games"][2]["label"] == "5th place"
    museum.rows.extend({"season": 2026, "week": 16, "manager": manager, "title_path": True,
                        "result": "L", "team_key": manager, "points": 90} for manager in ("3", "4"))
    live["week"] = 17
    live["games"] = [{"teams": [{"teamKey": a, "points": 0, "projected": None},
                                {"teamKey": b, "points": 0, "projected": None}]}
                     for a, b in [("1", "2"), ("3", "4"), ("5", "6")]]
    bracket["rounds"] = [{"week": 17, "games": [{"a": "1", "b": "2", "live": True}]}]
    board = stats.Museum.live_board(museum, live, bracket)
    assert [g["label"] for g in board["games"]] == ["", "3rd place", "5th place"]


def test_featured_matchup_uses_championship_path_in_postseason():
    rows = []

    def matchup(week, a, b, *, kind="regular", title=False):
        for team, opponent, points, opponent_points in ((a, b, 110, 100), (b, a, 100, 110)):
            rows.append({"season": 2026, "week": week, "team_key": team, "opponent_key": opponent,
                         "points": points, "opponent_points": opponent_points, "game_type": kind,
                         "title_path": title})

    for week in range(1, 6):
        for pair in (("c", "d"), ("a", "e"), ("b", "f")):
            matchup(week, *pair)
    for pair in (("a", "b"), ("c", "d"), ("e", "f")):
        matchup(6, *pair)
    matchup(15, "a", "b", kind="playoff", title=True)
    matchup(15, "c", "d", kind="consolation")
    matchup(15, "e", "f", kind="playoff", title=False)
    museum = SimpleNamespace(rows=rows, seasons={2026: {"playoff_start_week": 15, "end_week": 17}},
                             teams={key: {"name": key} for key in "abcdef"}, mgr=lambda key: key)
    generated = preview.matchup_previews(museum, None)
    by_week = {p["week"]: p for p in generated}
    assert [t["manager"] for t in by_week[6]["teams"]] == ["c", "d"]  # regular-season rivalry selection
    assert [t["manager"] for t in by_week[15]["teams"]] == ["a", "b"]

    live = {"season": 2026, "week": 16, "games": [
        {"teams": [{"teamKey": a}, {"teamKey": b}]} for a, b in (("c", "d"), ("e", "f"), ("a", "b"))]}
    board = {"season": 2026, "week": 16, "games": [
        {"kind": kind, "a": {"manager": a}, "b": {"manager": b}}
        for a, b, kind in (("c", "d", "consolation"), ("e", "f", "placement"), ("a", "b", "playoff"))]}
    generated = preview.matchup_previews(museum, live, board)
    assert [t["manager"] for t in generated[-1]["teams"]] == ["a", "b"] and generated[-1]["week"] == 16
    board["games"][-1]["kind"] = None  # A missing bracket classification must not select a consolation game.
    assert all(p["week"] != 16 for p in preview.matchup_previews(museum, live, board))
    assert all(p["week"] != 16 for p in preview.matchup_previews(museum, live))

    live["week"] = board["week"] = 17
    board["games"][-1]["kind"] = "playoff"
    assert [t["manager"] for t in preview.matchup_previews(museum, live, board)[-1]["teams"]] == ["a", "b"]


def test_streak_watch_excludes_toilet_bowl_during_playoffs():
    teams = {str(i): {"team_key": str(i), "season": 2026, "playoff_seed": i} for i in range(1, 13)}
    active = {str(i): {"manager": str(i), "kind": "W" if i % 2 else "L", "length": i + 1,
                       "end": {"season": 2026}} for i in range(1, 13)}
    museum = SimpleNamespace(latest={"season": 2026, "week": 14}, teams=teams,
        seasons={2026: {"playoff_start_week": 15, "end_week": 17, "num_playoff_teams": 6}},
        mgr=lambda key: key, name=lambda manager: manager,
        streak_entry=lambda streak: {"manager": streak["manager"], "value": streak["length"],
                                     "span": "Week 12 through Week 14", "caption": "still alive"})
    regular = stats.Museum.lobby_streaks(museum, active)
    assert [entry["manager"] for entry in regular] == [str(i) for i in range(12, 4, -1)]
    live = {"season": 2026, "week": 15, "games": []}
    postseason = stats.Museum.lobby_streaks(museum, active, live)
    assert [entry["manager"] for entry in postseason] == [str(i) for i in range(6, 0, -1)]
    assert all("regular-season" in entry["caption"] and "resumes next regular season" in entry["caption"]
               for entry in postseason)
    assert any(entry["manager"] == "5" and "won" in entry["caption"] for entry in postseason)
    museum.latest["week"] = 16
    assert [entry["manager"] for entry in stats.Museum.lobby_streaks(museum, active)] == [str(i) for i in range(6, 0, -1)]

    # When seeds are incomplete, filter explicitly identified consolation
    # games without guessing which other teams qualified.
    museum.teams["12"]["playoff_seed"] = None
    live["week"] = 17
    live["games"] = [{"kind": "consolation", "a": {"manager": "11"}, "b": {"manager": "12"}}]
    managers = {entry["manager"] for entry in stats.Museum.lobby_streaks(museum, active, live)}
    assert "11" not in managers and "12" not in managers and "10" in managers


def test_benchmarks_and_carry_use_only_final_regular_weeks(tmp_path):
    db_path = sample.generate(tmp_path / "s.sqlite", today=date(2026, 11, 14))
    stats.build(db_path, tmp_path)
    managers = json.loads((tmp_path / "managers.json").read_text())
    archives = {a["season"]: a for a in json.loads((tmp_path / "archives.json").read_text())}
    for m in managers:
        for s in m["seasons"]:
            if not s["trend"]:
                continue
            weeks = s["trend"]["weeks"]
            last = archives[s["season"]]["lastCompletedWeek"]
            assert all(w["week"] <= last for w in weeks)
            med = s["vsMedian"].split("-")
            assert int(med[0]) == sum(w["pts"] > w["med"] for w in weeks) == s["trend"]["aboveMedian"]
            # True record = head-to-head + median games, i.e. two games per week.
            assert sum(map(int, s["trueRecord"].split("-"))) == 2 * len(weeks)
            c = s["carry"]
            assert 0 < c["top1"] <= c["top3"] <= 1
            assert abs(sum(p["share"] for p in c["players"]) + c["other"]["share"] - 1) < 0.01
    lobby = json.loads((tmp_path / "lobby.json").read_text())
    assert any(h["kicker"] == "Carry job" for h in lobby["headlines"])
    bracket = lobby["playoffBracket"]
    assert bracket["projected"] and bracket["season"] == 2026
    assert len(bracket["rounds"]) == 3
    assert len(bracket["rounds"][0]["games"]) == 2
    assert len(bracket["rounds"][0]["byes"]) == 2
    picture = bracket["picture"]
    assert picture["spots"] == 6 and picture["weeksLeft"] > 0
    assert picture["aliveCount"] + picture["eliminatedCount"] == 12
    assert all(team["rank"] > picture["spots"] and team["gamesBack"] >= 0
               for team in picture["chasers"])


def test_live_week_shows_in_lobby_but_never_touches_records(tmp_path):
    import sqlite3
    from datetime import datetime, timezone
    db_path = sample.generate(tmp_path / "s.sqlite", today=date(2026, 11, 14))
    with sqlite3.connect(db_path) as conn:
        pairs = conn.execute("SELECT team_key, opponent_key FROM matchups WHERE season=2026 AND week=9 "
                             "AND team_key < opponent_key").fetchall()
    live = {"season": 2026, "week": 10, "final": False,
            "fetchedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "games": [{"label": "", "teams": [{"teamKey": a, "points": 999.0, "projected": 1000.0},
                                              {"teamKey": b, "points": 1.0, "projected": 90.0}]} for a, b in pairs]}
    live_path = tmp_path / "live.json"
    live_path.write_text(json.dumps(live))
    stats.build(db_path, tmp_path / "base", live_path=tmp_path / "missing.json")
    stats.build(db_path, tmp_path / "live", live_path=live_path)
    read = lambda d, f: json.loads((tmp_path / d / f).read_text())  # noqa: E731
    board = read("live", "lobby.json")["live"]
    assert board["week"] == 10 and not board["final"] and len(board["games"]) == len(pairs)
    assert board["games"][0]["leader"] == "a" and read("live", "meta.json")["liveUpdatedAt"]
    assert board["games"][0]["a"]["teamId"] is not None
    assert read("live", "lobby.json")["previews"][-1]["week"] == 10
    assert read("live", "lobby.json")["playoffRace"] is None  # outside the late-season race window
    for f in ("records.json", "shame.json", "managers.json"):
        assert read("live", f) == read("base", f), f
    live["week"] = 9  # already final in the database -> ignored
    live_path.write_text(json.dumps(live))
    stats.build(db_path, tmp_path / "stale", live_path=live_path)
    assert read("stale", "lobby.json")["live"] is None

# --- web scraper parsers (synthetic HTML mirroring Yahoo's markup) ---

from museum import scrape  # noqa: E402

LID = "111"


def _row(left_player, left_pts, slot, right_player, right_pts):
    return (f"<tr><td></td><td>{left_player}</td><td></td><td>{left_pts}</td><td></td><td>{slot}</td>"
            f"<td></td><td>{right_pts}</td><td></td><td>{right_player}</td><td></td></tr>")


def _player(pid, name, pos, href=None):
    href = href or f"https://sports.yahoo.com/nfl/players/{pid}"
    return (f'<div class="ysf-player-name"><a class="name" href="{href}">{name}</a>'
            f'<span class="D-b">X - {pos}</span></div>')


def test_scrape_settings_playoffs_and_roster():
    html = """<table id="settings-table"><tr><td>Max Teams:</td><td>12</td></tr>
    <tr><td>Playoffs:</td><td>6 teams - Week 15, 16 and 17 (ends Jan 4)</td></tr>
    <tr><td>Roster&nbsp;Positions:</td><td>QB, WR, W/R/T, K, DEF, BN, BN, IR</td></tr></table>"""
    s = scrape.parse_settings(html)
    assert (s["num_teams"], s["num_playoff_teams"], s["playoff_start_week"], s["end_week"]) == (12, 6, 15, 17)
    assert s["roster_positions"] == ["QB", "WR", "W/R/T", "K", "DEF"]


def test_scrape_matchup_rows_defense_and_empty_slots():
    html = (f'<div id="matchup-header"><a href="/f1/{LID}/4">A</a><a href="/f1/{LID}/9">B</a></div>'
            '<table id="statTable0"><tbody>'
            + _row(_player(30123, "Joe QB", "QB"), "21.5", "QB", "(Empty)", "")
            + _row(_player(0, "Chicago Bears", "DEF", "https://sports.yahoo.com/nfl/teams/chi/"), "7", "DEF",
                   _player(100018, "Detroit Lions", "DEF"), "-2")
            + _row("", "", "TOTAL", "", "")
            + "</tbody></table>")
    teams, rosters = scrape.parse_matchup(html, LID)
    assert teams == [4, 9]
    assert [(p["player_key"], p["selected_position"], p["points"]) for p in rosters[4]] == [
        ("p.30123", "QB", 21.5), ("p.def.bears", "DEF", 7.0)]
    assert [(p["player_key"], p["position"], p["points"]) for p in rosters[9]] == [("p.def.lions", "DEF", -2.0)]


def test_scrape_trade_groups_infer_source_team():
    def side(dest, players):
        ps = "".join(f'<p><a href="https://sports.yahoo.com/nfl/players/{pid}">{n}</a>'
                     f'<span class="F-position">X - WR</span><span title="Injured">Q</span></p>' for pid, n in players)
        return (f'<td>{ps} Traded to</td><td><a class="Tst-team-name" href="/f1/{LID}/{dest}">T{dest}</a>'
                '<span class="F-timestamp">Nov 15, 3:12 am</span></td>')
    html = (f'<table class="Tst-transaction-table"><tr><td><span class="F-trade"></span></td>{side(2, [(1, "A"), (3, "C")])}</tr>'
            f'<tr><td></td>{side(5, [(2, "B")])}</tr></table>')
    txs, has_next = scrape.parse_transactions(html, LID)
    assert len(txs) == 1 and not has_next
    assert [(m["player_name"], m["source"], m["dest"]) for m in txs[0]["moves"]] == [
        ("A", 5, 2), ("C", 5, 2), ("B", 2, 5)]


def test_scrape_draft_overall_pick_and_timestamp_rollover():
    html = ('<table><tr><th>Round 2</th></tr><tr><td class="first">3.</td>'
            '<td class="player"><a href="https://sports.yahoo.com/nfl/players/123">P</a><span>(GB - RB)</span></td>'
            '<td class="last" title="Team X">Team X</td></tr></table>')
    [pick] = scrape.parse_draft(html, 12)
    assert (pick["round"], pick["pick"], pick["position"], pick["team_name"]) == (2, 15, "RB", "Team X")
    assert scrape.parse_timestamp("Jan 2, 1:05 pm", 2025).date() == date(2026, 1, 2)
    assert scrape.parse_timestamp("Sep 9, 12:30 am", 2025).hour == 0


def test_clean_cookies_tolerates_pasted_quotes_and_prefix():
    assert scrape.clean_cookies("'A=1; B=2'\n") == "A=1; B=2"
    assert scrape.clean_cookies("Cookie: A=1; B=2") == "A=1; B=2"
    assert scrape.clean_cookies("-b 'A=1'") == "A=1"


def test_scrape_logos_only_from_team_links_or_single_team_rows():
    lid = "705220"
    html = f"""<table>
    <tr><td><a href="/f1/{lid}/3"><img src="https://yahoofantasysports-res.cloudinary.com/image/upload/t_s32sq/fantasy-logos/a.png"></a>
      <a href="/f1/{lid}/3">Roomba Raiders</a></td></tr>
    <tr><td><img src="//s.yimg.com/cv/apiv2/default/nfl/nfl_4.png"></td><td><a href="/f1/{lid}/4">Dyson</a></td></tr>
    <tr><td><a href="/f1/{lid}/players/123"><img src="https://s.yimg.com/iu/headshot.png"></a></td></tr>
    </table>
    <ul><li><img src="https://s.yimg.com/x/y.png"><a href="/f1/{lid}/5">A</a><a href="/f1/{lid}/6">B</a></li></ul>"""
    logos = scrape.parse_logos(html, lid)
    assert logos == {3: "https://yahoofantasysports-res.cloudinary.com/image/upload/t_s32sq/fantasy-logos/a.png",
                     4: "https://s.yimg.com/cv/apiv2/default/nfl/nfl_4.png"}
    assert scrape.is_default_logo(logos[4]) and not scrape.is_default_logo(logos[3])


def test_logos_latest_by_default_and_per_season(tmp_path, monkeypatch):
    import sqlite3
    db_path = sample.generate(tmp_path / "s.sqlite", today=date(2026, 11, 14))
    with sqlite3.connect(db_path) as conn:
        key = conn.execute("SELECT team_key FROM teams WHERE season=2026 ORDER BY team_id LIMIT 1").fetchone()[0]
        tid = int(key.rsplit(".", 1)[1])
        guid = conn.execute("SELECT manager_guid FROM teams WHERE team_key=?", (key,)).fetchone()[0]
        old = conn.execute("SELECT season, team_id FROM teams WHERE manager_guid=? AND season=2025", (guid,)).fetchone()
        conn.execute("UPDATE teams SET logo_url='https://x/new.png' WHERE team_key=?", (key,))
        conn.execute("UPDATE teams SET logo_url='https://x/old.png' WHERE season=2025 AND team_id=?", (old[1],))
        conn.execute("UPDATE teams SET logo_url='https://s.yimg.com/default/nfl.png' WHERE season=2026 AND team_id!=?",
                     (tid,))
    logos = tmp_path / "logos"
    for season, team, url in ((2026, tid, "https://x/new.png"), (2025, old[1], "https://x/old.png")):
        (logos / str(season)).mkdir(parents=True, exist_ok=True)
        (logos / str(season) / f"{scrape.logo_stem(team, url)}.png").write_bytes(b"png")
    monkeypatch.setattr(stats.config, "LOGOS_DIR", logos)
    stats.build(db_path, tmp_path / "out")
    meta = json.loads((tmp_path / "out" / "meta.json").read_text())
    with_logo = [m for m in meta["managers"] if m["logo"]]
    assert len(with_logo) == 1 and with_logo[0]["logo"].startswith(f"logos/2026/{tid}-")
    mid = with_logo[0]["id"]
    assert meta["logos"]["2025"][mid].startswith(f"logos/2025/{old[1]}-")
    assert len(meta["logos"]["2026"]) == 1  # default Yahoo avatars fall back to initials


def test_live_windows_follow_the_nfl_schedule():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from museum import nfl_schedule as ns

    et = ZoneInfo("America/New_York")
    at = lambda *a: datetime(*a, tzinfo=et)  # noqa: E731
    kick = lambda t: {"kickoff": t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "name": ""}  # noqa: E731
    games = [
        kick(at(2026, 10, 25, 9, 30)),   # London, EDT
        kick(at(2026, 10, 25, 13, 0)), kick(at(2026, 10, 25, 16, 25)),
        kick(at(2026, 10, 25, 20, 20)),  # SNF runs past midnight
        kick(at(2026, 11, 1, 9, 30)),    # London on the day DST ends (EST)
        kick(at(2026, 11, 4, 20, 15)),   # Wednesday game
    ]
    sched = {"fetched_at": "2026-10-28T12:00:00Z", "from": "2026-10-23", "to": "2026-11-05", "games": games}
    spans = ns.windows(games)
    assert spans[0] == (at(2026, 10, 25, 9, 15), at(2026, 10, 26, 0, 20))  # all of Sunday merged
    assert spans[1][0] == at(2026, 11, 1, 9, 15) and spans[1][0].astimezone(timezone.utc).hour == 14
    live = lambda *a: ns.decide(sched, at(*a))[0]  # noqa: E731
    assert not live(2026, 10, 25, 9, 0) and live(2026, 10, 25, 9, 20)       # early London kickoff
    assert live(2026, 10, 26, 0, 10)                                          # past midnight ET
    assert live(2026, 10, 26, 0, 30) and not live(2026, 10, 26, 0, 40)       # one final refresh, then stop
    assert live(2026, 11, 1, 9, 20) and not live(2026, 11, 1, 9, 0)          # DST change doesn't shift it
    assert live(2026, 11, 4, 21, 0) and not live(2026, 11, 2, 21, 0)         # Wednesday yes, bye-less Monday no
    # Missing or stale schedule → fixed fallback windows (Sunday 1 PM is live, Wednesday isn't).
    assert ns.decide(None, at(2026, 11, 8, 14, 0))[0] and not ns.decide(None, at(2026, 11, 4, 21, 0))[0]
    stale = ns.decide(sched, at(2026, 11, 8, 14, 0))
    assert stale[0] and stale[1].startswith("WARNING")


def test_bracket_order_and_shape():
    from museum import season
    assert season.bracket_order(8) == [1, 8, 4, 5, 2, 7, 3, 6]
    assert season.playoff_shape(12, 6, 15, 17) == {"teams": 6, "rounds": 3, "size": 8, "byes": 2}


def test_playoff_odds_are_reproducible_and_consistent():
    from museum import season
    teams = [f"t{i}" for i in range(6)]
    played = []
    for w in range(4):
        for i in range(0, 6, 2):
            a, b = teams[(i + w) % 6], teams[(i + w + 1) % 6]
            pa, pb = 100 + 10 * int(a[1:]), 100 + 10 * int(b[1:])
            played += [{"team": a, "opp": b, "pts": pa, "opp_pts": pb}, {"team": b, "opp": a, "pts": pb, "opp_pts": pa}]
    shape = season.playoff_shape(6, 4, 7, 8)
    remaining = [[("t0", "t1"), ("t2", "t3"), ("t4", "t5")], None]
    r1 = season.simulate(teams, played, remaining, shape, 2000, seed=7)
    r2 = season.simulate(teams, played, remaining, shape, 2000, seed=7)
    assert r1 == r2
    assert abs(sum(r["playoff"] for r in r1.values()) - 4) < 1e-9
    assert abs(sum(r["bye"] for r in r1.values()) - shape["byes"]) < 1e-9
    assert abs(sum(r["title"] for r in r1.values()) - 1) < 1e-9
    assert abs(sum(r["last"] for r in r1.values()) - 1) < 1e-9
    assert r1["t5"]["playoff"] > r1["t0"]["playoff"]
    # A finished season is certain: no remaining games and the bracket already decided.
    done = season.simulate(teams, played, [], shape, 50, seed=1)
    assert sorted(r["playoff"] for r in done.values()) == [0, 0, 1, 1, 1, 1]


def test_draft_grades_value_over_expected():
    from museum import draft
    assert draft.grade_for(3.0)[0].startswith("A") and draft.grade_for(-3.0)[0] == "F"
    picks = []
    n = 0
    for season in (2024, 2025):
        for r in range(1, 3):
            for team in "abcd":
                n += 1
                # Same expected slot value each round, but "a" (picking first) massively out-scores "d".
                pts = {"a": 300, "b": 150, "c": 100, "d": 20}[team] / r
                picks.append({"season": season, "pick": n, "round": r, "team_key": f"{season}.{team}", "manager": team,
                              "player_key": f"p{n}", "player_name": f"P{n}", "position": "RB", "season_points": pts})
    out = draft.grade_drafts(picks, {2024: True, 2025: True}, {}, {(2024, "2024.a", "p1"): 120.0})
    teams = out["teams"]
    assert teams["2024.a"]["rank"] == 1 and teams["2024.d"]["rank"] == 4
    assert teams["2024.a"]["gpa"] > teams["2024.d"]["gpa"]
    assert out["picks"][(2024, 1)]["kept"] == 120.0
    assert out["picks"][(2024, 1)]["tier"] in ("steal", "good")
    assert out["picks"][(2024, 4)]["tier"] in ("bust", "poor")
    gpa = draft.career_gpa(teams)
    assert gpa["a"]["gpa"] > gpa["d"]["gpa"]


def test_parse_pairings_reads_future_matchups():
    from museum import scrape
    html = """<div id="matchupweek"><div class="Bdrbot">Week 12 matchups</div><ul>
      <li class="Linkable"><a href="/f1/705220/3">A</a><a href="/f1/705220/3">A</a><a href="/f1/705220/7">B</a></li>
      <li class="Linkable"><a href="/f1/705220/1">C</a><a href="/f1/705220/12">D</a></li></ul></div>"""
    assert scrape.parse_pairings(html, "705220") == (12, [(3, 7), (1, 12)])


def _script(name):
    import importlib.util, pathlib
    path = pathlib.Path(__file__).resolve().parent.parent / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_scrape_alert_text_and_throttle():
    from datetime import datetime, timezone
    alert = _script("scrape_alert")
    assert "cookie" in alert.title_for(3).lower()
    assert "cookie" not in alert.title_for(1).lower()
    body = alert.body_for(3, "Live scores", "https://example/run/1", "k1kuma/raccoon-museum")
    assert "https://example/run/1" in body and "YAHOO_COOKIES" in body
    now = datetime(2026, 11, 15, 18, tzinfo=timezone.utc)
    assert alert.should_comment(None, now)
    assert not alert.should_comment("2026-11-15T15:00:00Z", now)
    assert alert.should_comment("2026-11-15T11:00:00Z", now)


def test_cookie_selection_only_sends_matching_yahoo_cookies():
    from types import SimpleNamespace as C
    rc = _script("refresh_cookies")
    jar = [
        C(domain=".yahoo.com", name="T", value="general", expires=None),
        C(domain="football.fantasysports.yahoo.com", name="T", value="specific", expires=None),
        C(domain=".yahoo.com", name="Y", value="y", expires=2_000_000_000),
        C(domain=".yahoo.com", name="OLD", value="x", expires=1),
        C(domain="mail.yahoo.com", name="M", value="m", expires=None),
        C(domain=".notyahoo.com", name="N", value="n", expires=None),
        C(domain=".evilyahoo.com", name="E", value="e", expires=None),
        C(domain=".yahoo.com", name="EMPTY", value="", expires=None),
    ]
    picked = rc.select_cookies(jar, now=1_800_000_000)
    assert picked == {"T": "specific", "Y": "y"}
    header = rc.cookie_header(picked)
    assert header == "T=specific; Y=y"
    assert rc.fingerprint(header) == rc.fingerprint("T=specific; Y=y") != rc.fingerprint("T=general; Y=y")
