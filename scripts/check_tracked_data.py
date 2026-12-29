"""Prevent accidental commits of additional league data or local credentials."""
from pathlib import Path, PurePosixPath
import subprocess

ROOT = Path(__file__).resolve().parents[1]
# Legacy public museum files intentionally remain tracked pending a migration.
DATA_ALLOWLIST = {
    "data/league.sqlite",
    "data/managers.yaml",
    "data/sample_managers.yaml",
    "data/nfl_schedule.json",
    "data/leagues/raccoons/league.yaml",
}


def unexpected_data(paths):
    for path in paths:
        name = PurePosixPath(path).name
        if path.startswith("data/") and path not in DATA_ALLOWLIST:
            yield path
        elif name == ".env" or (name.startswith(".env.") and name != ".env.example") or name.endswith(".token.json"):
            yield path
        elif name.endswith((".sqlite", ".sqlite-wal", ".sqlite-shm", ".sqlite-journal")) and path != "data/league.sqlite":
            yield path
        elif path.startswith("site/src/data/") and path.endswith(".json"):
            yield path


if __name__ == "__main__":
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    violations = list(unexpected_data(files))
    if violations:
        raise SystemExit("Unexpected tracked data or credential files. Review before committing:\n" + "\n".join(violations))
    print("Tracked data boundaries passed.")
