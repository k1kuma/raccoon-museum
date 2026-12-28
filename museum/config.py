"""Shared paths and environment loading."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LEAGUE_DB = DATA_DIR / "league.sqlite"
SAMPLE_DB = DATA_DIR / "sample.sqlite"
MANAGERS_YAML = DATA_DIR / "managers.yaml"
STATS_OUT = ROOT / "site" / "src" / "data"
# Team logos copied from Yahoo by the weekly scrape, served from site/public/logos/<season>/.
LOGOS_DIR = ROOT / "site" / "public" / "logos"
# In-progress week from `scrape --live`; deployed with the site but never committed.
LIVE_JSON = DATA_DIR / "live.json"

@dataclass(frozen=True)
class LeagueContext:
    slug: str
    name: str
    league_id: str
    seasons: str
    database: Path
    sample_database: Path
    managers: Path
    sample_managers: Path
    live: Path
    logos: Path
    output: Path

    @property
    def url(self) -> str:
        return f"https://football.fantasysports.yahoo.com/f1/{self.league_id}"


def league_context(slug: str = "raccoons", *, data_dir: Path = DATA_DIR) -> LeagueContext:
    """Load a named league and keep its files separate from every other league."""
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("League name must use lowercase letters, numbers and hyphens.")
    path = data_dir / "leagues" / slug / "league.yaml"
    if not path.is_file():
        raise ValueError(f"League configuration not found: {path}")
    raw = yaml.safe_load(path.read_text()) or {}
    if not isinstance(raw, dict) or not isinstance(raw.get("name"), str) or not raw["name"].strip():
        raise ValueError(f"League configuration {path} needs a name.")
    league_id = str(raw.get("league_id") or "")
    seasons = raw.get("seasons")
    if not league_id.isdigit() or not isinstance(seasons, dict) or not seasons:
        raise ValueError(f"League configuration {path} needs a numeric league_id and a seasons mapping.")
    if any(not str(year).isdigit() or not str(lid).isdigit() for year, lid in seasons.items()):
        raise ValueError(f"League configuration {path} has invalid season or league IDs.")
    season_spec = ",".join(f"{year}:{lid}" for year, lid in sorted(seasons.items(), key=lambda item: str(item[0])))
    primary = slug == "raccoons"
    folder = data_dir if primary else path.parent
    return LeagueContext(slug, raw["name"].strip(), league_id, season_spec,
                         folder / "league.sqlite", folder / "sample.sqlite", folder / "managers.yaml",
                         folder / "sample_managers.yaml", folder / "live.json",
                         LOGOS_DIR if primary else folder / "public" / "logos",
                         STATS_OUT if primary else folder / "generated")


DEFAULT_LEAGUE = league_context()
LEAGUE_ID = os.environ.get("YAHOO_LEAGUE_ID", DEFAULT_LEAGUE.league_id)
LEAGUE_NAME = DEFAULT_LEAGUE.name
LEAGUE_URL = f"https://football.fantasysports.yahoo.com/f1/{LEAGUE_ID}"
SEASONS = DEFAULT_LEAGUE.seasons


def load_dotenv() -> None:
    """Load a gitignored .env from the repo root without overriding real env vars."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)
