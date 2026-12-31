from datetime import date, timedelta

import pandas as pd
import pytest

from price_monitor import analysis, db
from price_monitor.config import Game
from price_monitor.stores import Price

HADES = Game("Hades", 1145360, "hades", 3000)
TERRARIA = Game("Terraria", 105600, "terraria", 1000)
TODAY = date(2026, 12, 9)


def prices(*rows: tuple[str, str, int, date]) -> pd.DataFrame:
    engine = db.connect(":memory:")
    for game, store, cents, day in rows:
        db.save_prices(engine, [Price(game, store, cents, 7399, 0, "u")], day)
    return analysis.load_prices(engine)


def test_stale_price_is_not_the_current_cheapest():
    df = prices(("Hades", "GOG", 999, TODAY - timedelta(days=60)), ("Hades", "Steam", 7399, TODAY))
    row = analysis.compare_stores(df, [HADES]).iloc[0]
    assert (row["cheapest_store"], row["cheapest_price"]) == ("Steam", 73.99)
    assert pd.isna(row["GOG"]) and pd.isna(row["difference"])
    assert not row["below_threshold"]
    assert row["historical_low"] == 9.99


def test_tracked_game_missing_from_the_last_run_stays_listed_without_a_current_price():
    df = prices(("Hades", "Steam", 999, TODAY - timedelta(days=1)), ("Terraria", "Steam", 3299, TODAY))
    table = analysis.compare_stores(df, [HADES, TERRARIA]).set_index("game")
    assert list(table.index) == ["Hades", "Terraria"]
    assert pd.isna(table.loc["Hades", "cheapest_price"])
    assert table.loc["Hades", "cheapest_store"] == ""
    assert not table.loc["Hades", "below_threshold"]


def test_game_no_longer_tracked_leaves_the_comparison():
    df = prices(("Hades", "Steam", 999, TODAY - timedelta(days=60)), ("Terraria", "Steam", 3299, TODAY))
    assert list(analysis.compare_stores(df, [TERRARIA])["game"]) == ["Terraria"]


@pytest.mark.parametrize(
    ("steam", "gog", "expected"), [(2499, 2499, "GOG / Steam"), (2499, 2999, "Steam"), (2999, 2499, "GOG")]
)
def test_tied_stores_are_all_named(steam, gog, expected):
    df = prices(("Hades", "Steam", steam, TODAY), ("Hades", "GOG", gog, TODAY))
    assert analysis.compare_stores(df, [HADES]).iloc[0]["cheapest_store"] == expected


def test_current_deals_are_the_last_run_prices_at_or_below_the_threshold():
    df = prices(
        ("Hades", "GOG", 999, TODAY - timedelta(days=1)),  # stale
        ("Hades", "Steam", 3000, TODAY),  # exactly at the threshold
        ("Terraria", "Steam", 3299, TODAY),
        ("Terraria", "GOG", 999, TODAY),
        ("No threshold", "Steam", 1, TODAY),
    )
    deals = analysis.current_deals(df, [HADES, TERRARIA, Game("No threshold", 1, None, None)])
    assert set(zip(deals["game"], deals["store"], strict=True)) == {("Hades", "Steam"), ("Terraria", "GOG")}
    assert deals.set_index("game")["threshold"].to_dict() == {"Hades": 30.0, "Terraria": 10.0}
