from __future__ import annotations

import pandas as pd
from sqlalchemy.engine import Engine

from .config import Game


def load_prices(engine: Engine) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT game, store, day, price_cents, base_price_cents, discount_pct, url FROM prices",
        engine,
    )
    df["day"] = pd.to_datetime(df["day"])
    df["price"] = df["price_cents"] / 100
    df["base_price"] = df["base_price_cents"] / 100
    return df.drop(columns=["price_cents", "base_price_cents"]).sort_values(["game", "store", "day"])


def latest(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby(["game", "store"], as_index=False).last()


def compare_stores(df: pd.DataFrame, games: list[Game]) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    table = latest(df).pivot(index="game", columns="store", values="price")
    stores = list(table.columns)
    table["cheapest_store"] = table[stores].idxmin(axis=1)
    table["cheapest_price"] = table[stores].min(axis=1)
    table["difference"] = (table[stores].max(axis=1) - table["cheapest_price"]).where(table[stores].count(axis=1) > 1)
    table["historical_low"] = df.groupby("game")["price"].min()
    thresholds = {g.name: (g.threshold_cents / 100 if g.threshold_cents is not None else None) for g in games}
    table["threshold"] = table.index.map(thresholds)
    table["below_threshold"] = table["cheapest_price"] <= table["threshold"]
    return table.reset_index().sort_values("game")


def price_drops(df: pd.DataFrame) -> pd.DataFrame:
    """A drop is the latest price being lower than the previous record for the same store."""
    rows = []
    for (game, store), group in df.groupby(["game", "store"]):
        if len(group) < 2:
            continue
        previous, current = group.iloc[-2], group.iloc[-1]
        if current["price"] < previous["price"]:
            rows.append(
                {
                    "game": game,
                    "store": store,
                    "day": current["day"],
                    "before": previous["price"],
                    "now": current["price"],
                    "drop_pct": round((1 - current["price"] / previous["price"]) * 100, 1),
                    "lowest_ever": current["price"] <= group["price"].min(),
                    "url": current["url"],
                }
            )
    columns = ["game", "store", "day", "before", "now", "drop_pct", "lowest_ever", "url"]
    return pd.DataFrame(rows, columns=columns).sort_values("drop_pct", ascending=False, ignore_index=True)
