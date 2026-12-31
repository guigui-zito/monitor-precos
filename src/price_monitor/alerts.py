"""Alert rule: notify when the price is at or below the game's threshold. After that, notify again
for the same store only if the price drops further, or if it went back above the threshold and
crossed it again.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import httpx
from sqlalchemy.engine import Engine

from . import db
from .config import Game
from .i18n import brl_cents, t
from .stores import Price

MAX_EMBEDS = 10  # Discord rejects a message with more


@dataclass(frozen=True)
class Alert:
    game: Game
    price: Price


def should_alert(engine: Engine, game: Game, price: Price, day: date) -> bool:
    threshold = game.threshold_cents
    if threshold is None or price.price_cents > threshold:
        return False
    previous = db.last_alert(engine, game.name, price.store)
    if previous is None:
        return True
    if previous["day"] == day.isoformat():
        return price.price_cents < previous["price_cents"]
    if price.price_cents < previous["price_cents"]:
        return True
    return db.rose_above(engine, game.name, price.store, previous["day"], day.isoformat(), threshold)


def build_message(alerts: list[Alert], lang: str = "en") -> dict:
    embeds = []
    for a in alerts:
        p = a.price
        lines = [t(lang, "alert_price", price=brl_cents(p.price_cents, lang), store=p.store)]
        if p.discount_pct:
            lines.append(t(lang, "alert_was", price=brl_cents(p.base_price_cents, lang), pct=p.discount_pct))
        embed = {
            "title": a.game.name,
            "url": p.url,
            "description": "\n".join(lines),
            "color": 0x2E9D5B,
        }
        if p.cover:
            embed["image"] = {"url": p.cover}
        embeds.append(embed)
    message: dict = {"username": t(lang, "alert_bot"), "embeds": embeds}
    if len(alerts) > 1:
        message["content"] = t(lang, "alert_many", n=len(alerts))
    return message


def send_discord(webhook_url: str, payload: dict, transport: httpx.BaseTransport | None = None) -> None:
    with httpx.Client(timeout=15.0, transport=transport) as client:
        resp = client.post(webhook_url, json=payload)
    if resp.status_code not in (200, 204):
        raise RuntimeError(f"Discord rejected the alert: HTTP {resp.status_code} {resp.text[:200]}")
