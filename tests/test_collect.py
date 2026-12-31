"""The `collect` command end to end, with both stores and Discord mocked."""

from datetime import UTC, date, datetime

import httpx
import pytest

from price_monitor import collect, config, db
from price_monitor.config import Game
from price_monitor.stores import Price, StoreError, fetch_gog, new_client

HADES = Game("Hades", 1145360, "hades", 3000)
TERRARIA = Game("Terraria", 105600, "terraria", 1000)


def gog_product(slug: str, amount: str) -> dict:
    money = {"amount": amount, "currency": "BRL"}
    return {"slug": slug, "price": {"finalMoney": money, "baseMoney": money}}


def client_for(handler) -> httpx.Client:
    return new_client(httpx.MockTransport(handler))


class Run:
    """Runs `collect` against a temporary database, one simulated day at a time."""

    def __init__(self, monkeypatch, tmp_path):
        self.monkeypatch = monkeypatch
        self.database = tmp_path / "prices.db"
        self.payloads: list[dict] = []
        self.discord_status = lambda payload: 204
        monkeypatch.setenv("DATABASE_URL", "")
        monkeypatch.setenv("PRICE_MONITOR_DB", str(self.database))
        monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.test/webhook")
        monkeypatch.setenv("ALERT_LANGUAGE", "en")
        monkeypatch.setattr(collect, "new_client", lambda: client_for(lambda r: httpx.Response(404, json={})))
        monkeypatch.setattr(collect, "send_discord", self._send)

    def _send(self, url, payload):
        self.payloads.append(payload)
        status = self.discord_status(payload)
        if status != 204:
            raise RuntimeError(f"HTTP {status}")

    def __call__(self, day: date, prices: list[Price], games: list[Game]) -> int:
        self.monkeypatch.setattr(collect, "today", lambda: day, raising=False)
        self.monkeypatch.setattr(collect, "load_games", lambda: games)
        self.monkeypatch.setattr(collect, "fetch_all", lambda client, games: (prices, [], {}))
        self.payloads.clear()
        return collect.main([])

    def alerted(self) -> list[str]:
        """Titles of the price alerts sent; collection issues have no link."""
        return [e["title"] for p in self.payloads for e in p["embeds"] if "url" in e]

    def query(self, function, *args):
        engine = db.connect(self.database)
        try:
            return function(engine, *args)
        finally:
            engine.dispose()


@pytest.fixture
def run(monkeypatch, tmp_path):
    return Run(monkeypatch, tmp_path)


def many_games(n: int) -> tuple[list[Game], list[Price]]:
    games = [Game(f"Game {i:02}", None, f"game_{i}", 1000) for i in range(n)]
    return games, [Price(g.name, "GOG", 500, 1000, 50, "u") for g in games]


def test_more_alerts_than_fit_in_one_message_are_all_sent(run):
    games, prices = many_games(12)
    assert run(date(2026, 12, 1), prices, games) == 0
    assert [len(p["embeds"]) for p in run.payloads] == [10, 2]
    assert run.alerted() == [g.name for g in games]


def test_alerts_discord_refused_are_sent_on_the_next_run(run):
    games, prices = many_games(12)
    run.discord_status = lambda payload: 204 if len(payload["embeds"]) == 10 else 500
    assert run(date(2026, 12, 1), prices, games) == 1

    run.discord_status = lambda payload: 204
    assert run(date(2026, 12, 2), prices, games) == 0
    assert run.alerted() == [g.name for g in games[10:]]


def test_zero_price_is_reported_but_never_stored_or_alerted(run):
    zero = Price("Hades", "Steam", 0, 7399, 100, "u")
    run(date(2026, 12, 1), [zero], [HADES])
    assert run.alerted() == []
    assert any("Hades came back at R$ 0.00 on Steam" in e["description"] for p in run.payloads for e in p["embeds"])
    assert run.query(db.history, "Hades", "Steam") == []

    run(date(2026, 12, 2), [Price("Hades", "Steam", 2499, 7399, 66, "u")], [HADES])
    assert run.alerted() == ["Hades"]


def test_prices_are_stored_under_the_sao_paulo_day(run):
    run(date(2026, 12, 1), [Price("Hades", "Steam", 7399, 7399, 0, "u")], [HADES])
    assert [r["day"] for r in run.query(db.history, "Hades", "Steam")] == ["2026-12-01"]


@pytest.mark.parametrize(
    ("utc", "expected"),
    [
        (datetime(2026, 12, 2, 1, 30, tzinfo=UTC), date(2026, 12, 1)),
        (datetime(2026, 12, 2, 13, 7, tzinfo=UTC), date(2026, 12, 2)),
    ],
)
def test_today_follows_sao_paulo_not_the_runner(utc, expected):
    assert config.today(utc) == expected


@pytest.mark.parametrize(
    "steam",
    [
        {"1145360": {"success": True, "data": {"price_overview": {"currency": "BRL"}}}},  # KeyError
        [{"appid": 1145360}],  # AttributeError
        {"1145360": {"success": True, "data": {"price_overview": {"currency": "BRL", "final": [], "initial": 1}}}},
    ],
)
def test_changed_steam_payload_does_not_stop_gog(steam):
    def handler(req):
        if "steampowered" in str(req.url):
            return httpx.Response(200, json=steam)
        return httpx.Response(200, json={"products": [gog_product("hades", "24.99")]})

    with client_for(handler) as c:
        prices, _, failed = collect.fetch_all(c, [HADES])
    assert [(p.store, p.price_cents) for p in prices] == [("GOG", 2499)]
    assert list(failed) == ["Steam"]
    assert "unexpected response" in failed["Steam"]


@pytest.mark.parametrize(
    "broken",
    [
        lambda: httpx.Response(502),
        lambda: httpx.Response(200, text="<html>"),
        lambda: httpx.Response(200, json={"products": [gog_product("hades", "free")]}),
        lambda: (_ for _ in ()).throw(httpx.ReadTimeout("timed out")),
    ],
    ids=["http-502", "not-json", "bad-amount", "timeout"],
)
def test_one_failed_gog_request_keeps_the_other_games(broken):
    def handler(req):
        if "Hades" in req.url.params["query"]:
            return broken()
        return httpx.Response(200, json={"products": [gog_product("terraria", "9.99")]})

    with client_for(handler) as c:
        for games in ([HADES, TERRARIA], [TERRARIA, HADES]):
            prices, warnings = fetch_gog(c, games)
            assert [p.game for p in prices] == ["Terraria"]
            assert len(warnings) == 1 and "Hades" in warnings[0]


def test_gog_fully_down_is_a_store_failure():
    with client_for(lambda r: httpx.Response(502)) as c, pytest.raises(StoreError, match="502"):
        fetch_gog(c, [HADES, TERRARIA])
