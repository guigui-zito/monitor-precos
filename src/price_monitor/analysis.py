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


def current_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Only the last run counts as current: a price missing from it may no longer be on offer."""
    return df[df["day"] == df["day"].max()]


def thresholds(games: list[Game]) -> dict[str, float]:
    return {g.name: g.threshold_cents / 100 for g in games if g.threshold_cents is not None}


def current_deals(df: pd.DataFrame, games: list[Game]) -> pd.DataFrame:
    current = current_prices(df)
    deals = current.assign(threshold=current["game"].map(thresholds(games)).astype(float))
    deals = deals[deals["price"] <= deals["threshold"]]
    return deals.sort_values(["discount_pct", "game", "store"], ascending=[False, True, True], ignore_index=True)


def compare_stores(df: pd.DataFrame, games: list[Game]) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    table = current_prices(df).pivot(index="game", columns="store", values="price")
    stores = sorted(df["store"].unique())
    # A tracked game that is out of the last run stays listed, with its history but no current price.
    tracked = {g.name for g in games} & set(df["game"])
    table = table.reindex(index=sorted(tracked | set(table.index)), columns=stores).rename_axis("game")
    table["cheapest_price"] = table[stores].min(axis=1)
    cheapest = table[stores].eq(table["cheapest_price"], axis=0)
    table["cheapest_store"] = [" / ".join(s for s in stores if row[s]) for _, row in cheapest.iterrows()]
    table["difference"] = (table[stores].max(axis=1) - table["cheapest_price"]).where(table[stores].count(axis=1) > 1)
    table["historical_low"] = df.groupby("game")["price"].min()
    table["threshold"] = table.index.map(thresholds(games)).astype(float)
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
