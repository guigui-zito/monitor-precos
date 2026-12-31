"""`generate-sample` command: creates sample/sample.db with 90 days of SIMULATED history.

It shows the dashboard before any real history exists. Prices start from the latest real
prices collected (if any) and get made-up sales. The database is flagged as sample data and
the dashboard shows a clear warning.
"""

from __future__ import annotations

import random
import sys
from datetime import timedelta
from pathlib import Path

from . import db
from .config import SAMPLE_DB, database_target, load_games, today
from .stores import Price

DAYS = 90
SALES = [(0.25, 7), (0.40, 10), (0.50, 5), (0.60, 14), (0.75, 4)]  # (discount, duration in days)


def real_base_prices() -> dict[tuple[str, str], tuple[int, str]]:
    target = database_target()
    if "://" not in target and not Path(target).exists():
        return {}
    engine = db.connect(target)
    try:
        return db.latest_base_prices(engine)
    finally:
        engine.dispose()


def simulate(base: int, rng: random.Random, sale_on_last_day: bool = False) -> list[tuple[int, int]]:
    series = []
    discount, remaining = 0.0, 0
    for day in range(DAYS):
        if sale_on_last_day and day == DAYS - 1:
            discount, remaining = rng.choice(SALES[1:])
        elif remaining == 0:
            discount = 0.0
            if rng.random() < 0.05:
                discount, remaining = rng.choice(SALES)
        else:
            remaining -= 1
        price = round(base * (1 - discount) / 10) * 10 - 1 if discount else base
        series.append((max(price, 0), round(discount * 100)))
    return series


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rng = random.Random(42)
    games = load_games()
    real = real_base_prices()
    last_day = today()

    if SAMPLE_DB.exists():
        SAMPLE_DB.unlink()
    engine = db.connect(SAMPLE_DB)
    db.mark_as_sample(engine)

    total = 0
    for game in games:
        for store, listed in (("Steam", game.steam_appid), ("GOG", game.gog_slug)):
            if not listed:
                continue
            base, url = real.get((game.name, store), (rng.choice([3999, 5999, 7999, 12999, 19999]), "https://example.com"))
            # Some sales start on the last day so the price-drop table has something to show.
            for i, (price, discount) in enumerate(simulate(base, rng, sale_on_last_day=rng.random() < 0.3)):
                day = last_day - timedelta(days=DAYS - 1 - i)
                db.save_prices(engine, [Price(game.name, store, price, base, discount, url)], day)
                total += 1
    engine.dispose()
    print(f"{total} SIMULATED prices saved to {SAMPLE_DB} (flagged as sample data).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
