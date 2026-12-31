"""Runs the real Streamlit script headless, against the shipped sample or a temporary database."""

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from price_monitor import config, db
from price_monitor.stores import Price

SRC = Path(__file__).resolve().parents[1] / "src"
DASHBOARD = SRC / "price_monitor" / "dashboard.py"
DEPLOYED = SRC / "monitor_precos" / "dashboard.py"  # what the live app runs


def open_dashboard(script: Path = DASHBOARD, **query: str) -> AppTest:
    app = AppTest.from_file(str(script), default_timeout=60)
    for name, value in query.items():
        app.query_params[name] = value
    app.run()
    assert not app.exception
    return app


@pytest.fixture
def real_db(monkeypatch, tmp_path):
    path = tmp_path / "prices.db"
    monkeypatch.setenv("PRICE_MONITOR_DB", str(path))

    def fill(*rows: tuple[str, str, int, date]) -> None:
        engine = db.connect(path)
        for game, store, cents, day in rows:
            db.save_prices(engine, [Price(game, store, cents, 7399, 0, "https://store.test")], day)
        engine.dispose()

    return fill


@pytest.fixture
def sample_only(monkeypatch, tmp_path):
    monkeypatch.setenv("PRICE_MONITOR_DB", str(tmp_path / "missing.db"))


@pytest.mark.parametrize("script", [DASHBOARD, DEPLOYED], ids=["dashboard", "deployed-entrypoint"])
@pytest.mark.parametrize(
    ("lang", "title", "first_section"),
    [("en", "Game price monitor", "Current deals"), ("pt", "Monitor de preços de jogos", "Ofertas do momento")],
)
def test_renders_the_sample_with_deals_first(sample_only, script, lang, title, first_section):
    app = open_dashboard(script, lang=lang)
    assert app.title[0].value == title
    assert app.subheader[0].value == first_section
    assert list(app.dataframe[0].value["game"]) == ["Stardew Valley", "Hollow Knight", "Terraria"]


def test_switching_language_keeps_the_chosen_game(sample_only):
    app = open_dashboard()
    app.selectbox(key="chart_game").select("Terraria").run()
    app.sidebar.radio[0].set_value("pt").run()
    assert not app.exception
    assert app.title[0].value == "Monitor de preços de jogos"
    assert app.selectbox(key="chart_game").value == "Terraria"


@pytest.mark.parametrize("lang", ["en", "pt"])
def test_price_columns_are_numeric_so_they_sort_by_value(sample_only, lang):
    app = open_dashboard(lang=lang)
    prices = {"price", "base_price", "threshold", "before", "now", "Steam", "GOG", "difference", "historical_low"}
    seen = set()
    for table in app.dataframe:
        for column in prices & set(table.value.columns):
            assert pd.api.types.is_numeric_dtype(table.value[column]), column
            seen.add(column)
    assert seen == prices


def test_overlapping_stores_are_told_apart_by_dash(real_db):
    real_db(("Hades", "GOG", 7399, config.today()), ("Hades", "Steam", 7399, config.today()))
    app = open_dashboard()
    spec = json.loads(app.get("vega_lite_chart")[0].proto.spec)
    dashes = [layer["encoding"]["strokeDash"]["scale"] for layer in spec["layer"] if "strokeDash" in layer["encoding"]]
    assert dashes == [{"domain": ["Steam", "GOG"], "range": [[1, 0], [6, 6]]}]


def test_real_data_without_deals_or_recent_runs_says_so(real_db):
    old = config.today() - timedelta(days=5)
    real_db(("Hades", "Steam", 7399, old))
    app = open_dashboard()
    assert any("No price is at or below" in m.value for m in app.markdown)
    assert any("No collection since" in w.value for w in app.warning)


def test_recent_run_has_no_outdated_warning(real_db):
    real_db(("Hades", "Steam", 7399, config.today() - timedelta(days=1)))
    assert not open_dashboard().warning


def test_missing_and_empty_databases_do_not_crash(real_db):
    real_db()
    app = open_dashboard()
    assert any("The database is empty." in i.value for i in app.info)


def test_missing_price_is_shown_as_a_dash(sample_only):
    for table in open_dashboard().dataframe:
        assert table.proto.placeholder == "—"
