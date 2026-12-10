"""Sanity checks on each collection, reported to Discord separately from price alerts.

An issue is reported once: the keys of the issues still open are kept in the `meta` table, and only
issues missing from that list are sent. When an issue goes away it leaves the list, so it is
reported again if it comes back.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy.engine import Engine

from . import db
from .config import Game
from .i18n import brl_cents, t
from .stores import Price

OPEN_ISSUES_KEY = "open_health_issues"
BIG_DROP = 0.9


@dataclass(frozen=True)
class Issue:
    kind: str  # store_failed, zero_price, big_drop or missing
    store: str
    game: str | None = None
    before_cents: int | None = None
    now_cents: int | None = None
    detail: str = ""

    @property
    def key(self) -> str:
        return ":".join(filter(None, (self.kind, self.store, self.game)))


def listed_stores(game: Game) -> list[str]:
    return [store for store, listed in (("Steam", game.steam_appid), ("GOG", game.gog_slug)) if listed]


def find_issues(
    games: list[Game],
    prices: list[Price],
    failed_stores: dict[str, str],
    previous_cents: dict[tuple[str, str], int],
) -> list[Issue]:
    issues = [Issue("store_failed", store, detail=error) for store, error in failed_stores.items()]
    for p in prices:
        before = previous_cents.get((p.game, p.store))
        if p.price_cents == 0:
            issues.append(Issue("zero_price", p.store, p.game, before, 0))
        elif before and p.price_cents < before * (1 - BIG_DROP):
            issues.append(Issue("big_drop", p.store, p.game, before, p.price_cents))
    collected = {(p.game, p.store) for p in prices}
    for game in games:
        for store in listed_stores(game):
            # A failed store already has its own issue; listing every game again would be noise.
            if store not in failed_stores and (game.name, store) not in collected:
                issues.append(Issue("missing", store, game.name))
    return issues


def open_issue_keys(engine: Engine) -> set[str]:
    stored = db.get_meta(engine, OPEN_ISSUES_KEY)
    return set(json.loads(stored)) if stored else set()


def new_issues(engine: Engine, issues: list[Issue]) -> list[Issue]:
    already = open_issue_keys(engine)
    return [i for i in issues if i.key not in already]


def remember_open_issues(engine: Engine, issues: list[Issue]) -> None:
    db.set_meta(engine, OPEN_ISSUES_KEY, json.dumps(sorted({i.key for i in issues})))


def describe(issue: Issue, lang: str) -> str:
    values = {"store": issue.store, "game": issue.game, "detail": issue.detail[:150]}
    if issue.before_cents is not None:
        values["before"] = brl_cents(issue.before_cents, lang)
    if issue.now_cents is not None:
        values["now"] = brl_cents(issue.now_cents, lang)
    return t(lang, f"issue_{issue.kind}", **values)


def build_health_message(issues: list[Issue], lang: str = "en") -> dict:
    return {
        "username": t(lang, "alert_bot"),
        "embeds": [
            {
                "title": t(lang, "issues_title"),
                "description": "\n".join(f"• {describe(i, lang)}" for i in issues),
                "color": 0xD29922,
            }
        ],
    }
