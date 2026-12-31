from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
GAMES_FILE = ROOT / "games.toml"
DEFAULT_DB = ROOT / "data" / "prices.db"
# Versioned so the public dashboard has something to show while the real history is short.
SAMPLE_DB = ROOT / "sample" / "sample.db"

LANGUAGES = ("en", "pt")
TIMEZONE = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class Game:
    name: str
    steam_appid: int | None
    gog_slug: str | None
    threshold_cents: int | None


def today(now: datetime | None = None) -> date:
    """The day in São Paulo: GitHub's runners are on UTC, where an evening run is already tomorrow."""
    return (now or datetime.now(UTC)).astimezone(TIMEZONE).date()


def to_cents(value: float | int | str) -> int:
    return round(float(value) * 100)


def load_games(path: Path = GAMES_FILE) -> list[Game]:
    with open(path, "rb") as f:
        data = tomllib.load(f)
    games = []
    for item in data.get("game", []):
        threshold = item.get("threshold")
        games.append(
            Game(
                name=item["name"],
                steam_appid=item.get("steam_appid"),
                gog_slug=item.get("gog_slug"),
                threshold_cents=to_cents(threshold) if threshold is not None else None,
            )
        )
    names = [g.name for g in games]
    duplicates = {n for n in names if names.count(n) > 1}
    if duplicates:
        raise ValueError(f"Duplicate names in {path.name}: {', '.join(sorted(duplicates))}")
    return games


def load_env(path: Path = ROOT / ".env") -> None:
    """Variables already set in the environment take precedence over .env."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def database_target() -> str:
    """DATABASE_URL (cloud Postgres) > PRICE_MONITOR_DB (another SQLite file) > data/prices.db."""
    return os.environ.get("DATABASE_URL") or os.environ.get("PRICE_MONITOR_DB") or str(DEFAULT_DB)


def describe_target(target: str) -> str:
    """For logs: never prints the password of a database URL."""
    if "://" in target:
        scheme, rest = target.split("://", 1)
        return f"{scheme}://{rest.rsplit('@', 1)[-1].split('?')[0]}"
    return target


def alert_language() -> str:
    lang = os.environ.get("ALERT_LANGUAGE", "en").strip().lower()[:2]
    return lang if lang in LANGUAGES else "en"
