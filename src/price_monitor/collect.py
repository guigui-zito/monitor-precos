"""`collect` command: fetches today's prices, stores them and sends the alerts."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from datetime import date

import httpx

from . import db
from .alerts import MAX_EMBEDS, Alert, build_message, send_discord, should_alert
from .config import alert_language, database_target, describe_target, load_env, load_games, today
from .health import Issue, build_health_message, describe, find_issues, new_issues, remember_open_issues
from .i18n import brl_cents, t
from .stores import STORES, Price, describe_error, new_client, steam_cover


def fetch_all(client: httpx.Client, games) -> tuple[list[Price], list[str], dict[str, str]]:
    """A store that is down is reported in the failed dict and doesn't stop the others."""
    prices: list[Price] = []
    warnings: list[str] = []
    failed: dict[str, str] = {}
    for name, fetch in STORES.items():
        try:
            p, w = fetch(client, games)
        # The payloads are undocumented, so a change can surface as any exception type.
        except Exception as e:
            failed[name] = describe_error(e)
            warnings.append(f"{name}: failed ({failed[name]})")
            continue
        prices.extend(p)
        warnings.extend(w)
    return prices, warnings, failed


def report_issues(engine, issues: list[Issue], webhook: str, lang: str, enabled: bool) -> None:
    for i in issues:
        print(f"  issue: {describe(i, 'en')}")
    if not enabled:
        return
    fresh = new_issues(engine, issues)
    unsent: list[Issue] = []
    if fresh:
        if not webhook:
            print(f"{len(fresh)} new collection issue(s), but DISCORD_WEBHOOK_URL is not set.")
            unsent = fresh
        else:
            try:
                send_discord(webhook, build_health_message(fresh, lang))
                print(f"Collection issues sent to Discord: {len(fresh)}")
            except (httpx.HTTPError, RuntimeError) as e:
                print(f"Failed to send the collection issues: {e}")
                unsent = fresh
    # Unsent issues stay out of the list so the next run tries again.
    remember_open_issues(engine, [i for i in issues if i not in unsent])


def send_alerts(engine, alerts: list[Alert], webhook: str, lang: str, day: date) -> bool:
    """Only delivered alerts are recorded, so the next run retries the others."""
    ok = True
    for i in range(0, len(alerts), MAX_EMBEDS):
        batch = alerts[i : i + MAX_EMBEDS]
        names = ", ".join(f"{a.game.name} ({a.price.store})" for a in batch)
        try:
            send_discord(webhook, build_message(batch, lang))
        except (httpx.HTTPError, RuntimeError) as e:
            print(f"Failed to send the alert for {names}: {e}")
            ok = False
            continue
        for a in batch:
            db.record_alert(engine, a.game.name, a.price.store, day, a.price.price_cents)
        print(f"Alert sent to Discord: {names}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="collect", description=__doc__)
    parser.add_argument("--no-alert", action="store_true", help="only collect and store, no Discord alert")
    parser.add_argument("--test-alert", action="store_true", help="send a test message to Discord and exit")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_env()
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    lang = alert_language()

    if args.test_alert:
        if not webhook:
            print("Set DISCORD_WEBHOOK_URL in the .env file (see .env.example).")
            return 2
        send_discord(webhook, {"username": t(lang, "alert_bot"), "content": t(lang, "alert_test")})
        print("Test message sent to Discord.")
        return 0

    games = load_games()
    day = today()
    with new_client() as client:
        prices, warnings, failed = fetch_all(client, games)

    target = describe_target(database_target())
    engine = db.connect(database_target())
    if db.is_sample(engine):
        print(f"{target} holds sample data; use another database for real data.")
        return 2

    # Alerts and issues are decided before saving today, so they compare against the previous history.
    issues = find_issues(games, prices, failed, db.prices_before(engine, day))
    # Zero is a store glitch, not a deal: stored or alerted, it would become the price to beat.
    prices = [p for p in prices if p.price_cents > 0]
    by_name = {g.name: g for g in games}
    alerts = [Alert(by_name[p.game], p) for p in prices if should_alert(engine, by_name[p.game], p, day)]
    db.save_prices(engine, prices, day)
    if alerts and not args.no_alert:
        with new_client() as client:
            alerts = [
                Alert(a.game, replace(a.price, cover=steam_cover(client, a.game.steam_appid)))
                if a.price.cover is None and a.price.store == "Steam" and a.game.steam_appid
                else a
                for a in alerts
            ]

    print(f"{day.isoformat()}: {len(prices)} prices saved to {target}")
    for p in sorted(prices, key=lambda p: (p.game, p.store)):
        discount = f"  (-{p.discount_pct}%)" if p.discount_pct else ""
        print(f"  {p.game:<34} {p.store:<6} {brl_cents(p.price_cents, 'en'):>12}{discount}")
    for w in warnings:
        print(f"  warning: {w}")
    report_issues(engine, issues, webhook, lang, enabled=not args.no_alert)

    alerts_ok = True
    if alerts and not args.no_alert:
        if not webhook:
            print(f"{len(alerts)} game(s) below threshold, but DISCORD_WEBHOOK_URL is not set.")
        else:
            alerts_ok = send_alerts(engine, alerts, webhook, lang, day)
    elif not alerts:
        print("No new game below threshold.")

    engine.dispose()
    return 0 if prices and alerts_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
