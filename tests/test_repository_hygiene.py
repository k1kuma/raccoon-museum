from scripts.check_tracked_data import unexpected_data


def test_tracked_data_guard_preserves_legacy_and_rejects_new_private_files():
    assert list(unexpected_data([
        "data/league.sqlite", "data/managers.yaml", "data/leagues/raccoons/league.yaml",
        "data/nfl_schedule.json", "data/sample_managers.yaml", "site/public/logos/team.png",
        "museum/config.py", ".env.example",
    ])) == []
    blocked = [
        "data/leagues/other/league.yaml", "data/leagues/other/league.sqlite",
        "private.sqlite", "backup/league.sqlite-wal", "service/.env",
        "service/.env.local", "auth.token.json", "site/src/data/meta.json",
    ]
    assert list(unexpected_data(blocked)) == blocked
