import json
import os
import uuid
from datetime import date

import httpx
import pytest
import sqlalchemy as sa

from price_monitor import analysis, db, health
from price_monitor.alerts import Alert, build_message, send_discord, should_alert
from price_monitor.collect import fetch_all, report_issues
from price_monitor.config import Game, alert_language, describe_target, load_games
from price_monitor.i18n import TEXTS, brl, brl_cents
from price_monitor.stores import Price, fetch_gog, fetch_steam, new_client, steam_cover

WITCHER = Game("The Witcher 3: Wild Hunt", 292030, "the_witcher_3_wild_hunt_game_of_the_year_edition", 3000)
FREE = Game("Free Game", 570, None, None)

STEAM_RESP = {
    "292030": {
        "success": True,
        "data": {"price_overview": {"currency": "BRL", "initial": 12999, "final": 2599, "discount_percent": 80}},
    },
    "570": {"success": True, "data": []},
}

GOG_RESP = {
    "products": [
        {"slug": "the_witcher_3_wild_hunt_complete_edition", "price": {}},
        {
            "slug": "the_witcher_3_wild_hunt_game_of_the_year_edition",
            "coverHorizontal": "https://images.gog-statics.com/witcher.png",
            "price": {
                "finalMoney": {"amount": "35.99", "currency": "BRL"},
                "baseMoney": {"amount": "159.99", "currency": "BRL"},
            },
        },
    ]
}


def transport(routes: dict[str, tuple[int, object]], calls: list | None = None):
    def handler(req: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(req)
        for fragment, (status, body) in routes.items():
            if fragment in str(req.url):
                return httpx.Response(status, json=body)
        return httpx.Response(404, json={})

    return httpx.MockTransport(handler)


def price(cents: int, store: str = "Steam") -> Price:
    return Price(WITCHER.name, store, cents, 12999, 0, "u")


# stores


def test_steam_reads_price_and_skips_free_game():
    calls = []
    with new_client(transport({"steampowered": (200, STEAM_RESP)}, calls)) as c:
        prices, warnings = fetch_steam(c, [WITCHER, FREE])
    assert prices == [Price(WITCHER.name, "Steam", 2599, 12999, 80, "https://store.steampowered.com/app/292030/")]
    assert warnings and "Free Game" in warnings[0]
    # one request for both games, with Brazilian prices
    assert len(calls) == 1
    assert calls[0].url.params["cc"] == "br"
    assert calls[0].url.params["appids"] == "292030,570"


def test_gog_picks_product_by_slug():
    calls = []
    with new_client(transport({"catalog.gog": (200, GOG_RESP)}, calls)) as c:
        prices, warnings = fetch_gog(c, [WITCHER])
    assert warnings == []
    assert (prices[0].price_cents, prices[0].base_price_cents, prices[0].discount_pct) == (3599, 15999, 78)
    assert prices[0].cover == "https://images.gog-statics.com/witcher.png"
    assert calls[0].url.params["query"] == "like:The Witcher 3"


def test_store_down_does_not_stop_the_others():
    routes = {"steampowered": (503, {}), "catalog.gog": (200, GOG_RESP)}
    with new_client(transport(routes)) as c:
        prices, warnings, failed = fetch_all(c, [WITCHER])
    assert [p.store for p in prices] == ["GOG"]
    assert any("Steam: failed" in w for w in warnings)
    assert list(failed) == ["Steam"]


def test_steam_cover_uses_api_with_fallback():
    resp = {"292030": {"success": True, "data": {"header_image": "https://cdn/hash/header.jpg"}}}
    with new_client(transport({"steampowered": (200, resp)})) as c:
        assert steam_cover(c, 292030) == "https://cdn/hash/header.jpg"
    with new_client(transport({"steampowered": (500, None)})) as c:
        assert steam_cover(c, 292030).endswith("/apps/292030/header.jpg")


def test_project_games_file_is_valid():
    games = load_games()
    assert len(games) >= 5
    assert all(g.steam_appid for g in games)


# database


def test_saving_twice_on_the_same_day_updates_instead_of_duplicating():
    engine = db.connect(":memory:")
    db.save_prices(engine, [price(5000)], date(2026, 12, 1))
    db.save_prices(engine, [price(4000)], date(2026, 12, 1))
    assert db.history(engine, WITCHER.name, "Steam") == [{"day": "2026-12-01", "price_cents": 4000}]


LEGACY_SCHEMA = [
    """CREATE TABLE precos (jogo TEXT NOT NULL, loja TEXT NOT NULL, dia TEXT NOT NULL,
       preco_centavos INTEGER NOT NULL, preco_base_centavos INTEGER NOT NULL, desconto_pct INTEGER NOT NULL DEFAULT 0,
       url TEXT NOT NULL, coletado_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (jogo, loja, dia))""",
    """CREATE TABLE alertas (jogo TEXT NOT NULL, loja TEXT NOT NULL, dia TEXT NOT NULL, preco_centavos INTEGER NOT NULL,
       enviado_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (jogo, loja, dia))""",
    "CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)",
    "INSERT INTO precos (jogo, loja, dia, preco_centavos, preco_base_centavos, desconto_pct, url) "
    "VALUES ('The Witcher 3: Wild Hunt', 'Steam', '2026-12-09', 6399, 15999, 60, 'u')",
    "INSERT INTO alertas (jogo, loja, dia, preco_centavos) VALUES ('The Witcher 3: Wild Hunt', 'Steam', '2026-12-09', 6399)",
]


def check_migrated(engine):
    assert db.history(engine, WITCHER.name, "Steam") == [{"day": "2026-12-09", "price_cents": 6399}]
    assert db.last_alert(engine, WITCHER.name, "Steam") == {"day": "2026-12-09", "price_cents": 6399}
    tables = set(sa.inspect(engine).get_table_names())
    assert {"prices", "alerts", "meta"} <= tables and not {"precos", "alertas"} & tables
    db.save_prices(engine, [price(5000)], date(2026, 12, 10))
    db.mark_as_sample(engine)
    assert db.is_sample(engine)


def test_legacy_portuguese_schema_is_migrated_keeping_history():
    engine = db.connect(":memory:", create_tables=False)
    with engine.begin() as c:
        for statement in LEGACY_SCHEMA:
            c.execute(sa.text(statement))
    with engine.begin() as c:
        changes = db.migrate_legacy_schema(c)
        assert "precos -> prices" in changes and "meta.chave -> name" in changes
        assert db.migrate_legacy_schema(c) == []  # idempotent
        for statement in db.SCHEMA:
            c.execute(sa.text(statement))
    check_migrated(engine)


# alerts


def test_alert_fires_once_and_rearms_after_going_back_up():
    engine = db.connect(":memory:")
    d1, d2, d3, d4, d5 = (date(2026, 12, d) for d in range(1, 6))

    assert not should_alert(engine, WITCHER, price(5000), d1)  # above threshold

    assert should_alert(engine, WITCHER, price(2999), d2)  # crossed the threshold
    db.save_prices(engine, [price(2999)], d2)
    db.record_alert(engine, WITCHER.name, "Steam", d2, 2999)

    assert not should_alert(engine, WITCHER, price(2999), d3)  # same price: no repeat
    db.save_prices(engine, [price(2999)], d3)
    assert should_alert(engine, WITCHER, price(2499), d3)  # dropped further

    db.save_prices(engine, [price(5000)], d4)  # sale ended
    assert should_alert(engine, WITCHER, price(2999), d5)  # crossed again


def test_game_without_threshold_never_alerts():
    engine = db.connect(":memory:")
    assert not should_alert(engine, FREE, Price(FREE.name, "Steam", 0, 0, 0, "u"), date(2026, 12, 1))


@pytest.mark.parametrize(
    ("lang", "price_line", "was_line"),
    [("en", "**R$ 25.99** on GOG", "was R$ 159.99 (-84%)"), ("pt", "**R$ 25,99** na GOG", "de R$ 159,99 (-84%)")],
)
def test_message_follows_language(lang, price_line, was_line):
    alert = Alert(WITCHER, Price(WITCHER.name, "GOG", 2599, 15999, 84, "https://gog/x", "https://img/cover.jpg"))
    embed = build_message([alert], lang)["embeds"][0]
    assert embed["title"] == WITCHER.name
    assert embed["description"] == f"{price_line}\n{was_line}"
    assert embed["image"] == {"url": "https://img/cover.jpg"}


def test_message_without_cover_has_no_image():
    assert "image" not in build_message([Alert(WITCHER, price(2599))])["embeds"][0]


def test_send_to_discord():
    msg = build_message([Alert(WITCHER, price(2599))])
    received = []

    def handler(req):
        received.append(json.loads(req.content))
        return httpx.Response(204)

    send_discord("https://discord.test/webhook", msg, transport=httpx.MockTransport(handler))
    assert received == [msg]
    with pytest.raises(RuntimeError):
        send_discord("https://discord.test/webhook", msg, transport=httpx.MockTransport(lambda r: httpx.Response(401)))


def test_alert_language_defaults_to_english(monkeypatch):
    monkeypatch.delenv("ALERT_LANGUAGE", raising=False)
    assert alert_language() == "en"
    monkeypatch.setenv("ALERT_LANGUAGE", "pt-BR")
    assert alert_language() == "pt"
    monkeypatch.setenv("ALERT_LANGUAGE", "fr")
    assert alert_language() == "en"


# i18n


def test_both_languages_have_the_same_keys():
    assert TEXTS["en"].keys() == TEXTS["pt"].keys()


def test_brl_formatting():
    assert brl_cents(123456, "pt") == "R$ 1.234,56"
    assert brl_cents(123456, "en") == "R$ 1,234.56"
    assert brl(float("nan"), "en") == "—"


# analysis


def test_store_comparison_and_drops():
    engine = db.connect(":memory:")
    db.save_prices(engine, [price(5000, "Steam"), price(4500, "GOG")], date(2026, 12, 1))
    db.save_prices(engine, [price(2500, "Steam"), price(4500, "GOG")], date(2026, 12, 2))
    df = analysis.load_prices(engine)

    row = analysis.compare_stores(df, [WITCHER]).iloc[0]
    assert (row["cheapest_store"], row["cheapest_price"], row["difference"]) == ("Steam", 25.0, 20.0)
    assert bool(row["below_threshold"])

    drops = analysis.price_drops(df)
    assert list(drops["store"]) == ["Steam"]
    assert drops.iloc[0]["drop_pct"] == 50.0
    assert bool(drops.iloc[0]["lowest_ever"])


# config


def test_database_url():
    assert db.database_url("postgresql://u:s@host/db?sslmode=require").startswith("postgresql+psycopg://")
    assert db.database_url(":memory:") == "sqlite://"


def test_logs_never_show_the_database_password():
    assert describe_target("postgresql://user:secret@ep-x.neon.tech/neondb?sslmode=require") == (
        "postgresql://ep-x.neon.tech/neondb"
    )


# PostgreSQL (CI)


@pytest.fixture
def postgres():
    """Only with TEST_DATABASE_URL set; uses a throwaway schema so real data is never touched."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    schema = f"test_{uuid.uuid4().hex[:8]}"
    admin = sa.create_engine(db.database_url(url))
    with admin.begin() as c:
        c.execute(sa.text(f"CREATE SCHEMA {schema}"))
    engine = sa.create_engine(db.database_url(url), connect_args={"options": f"-csearch_path={schema}"})
    yield engine
    engine.dispose()
    with admin.begin() as c:
        c.execute(sa.text(f"DROP SCHEMA {schema} CASCADE"))
    admin.dispose()


def create_schema(engine):
    with engine.begin() as c:
        db.migrate_legacy_schema(c)
        for statement in db.SCHEMA:
            c.execute(sa.text(statement))


def test_full_flow_on_postgres(postgres):
    create_schema(postgres)
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    db.save_prices(postgres, [price(5000)], d1)
    db.save_prices(postgres, [price(5000)], d1)
    assert should_alert(postgres, WITCHER, price(2999), d2)
    db.save_prices(postgres, [price(2999)], d2)
    db.record_alert(postgres, WITCHER.name, "Steam", d2, 2999)
    assert not should_alert(postgres, WITCHER, price(2999), d2)
    assert len(db.history(postgres, WITCHER.name, "Steam")) == 2
    assert len(analysis.load_prices(postgres)) == 2


def test_legacy_schema_migration_on_postgres_keeps_read_only_grants(postgres):
    with postgres.begin() as c:
        for statement in LEGACY_SCHEMA:
            c.execute(sa.text(statement))
        role = f"reader_{uuid.uuid4().hex[:8]}"
        c.execute(sa.text(f"CREATE ROLE {role}"))
        c.execute(sa.text(f"GRANT SELECT ON precos, meta TO {role}"))
    try:
        create_schema(postgres)
        check_migrated(postgres)
        with postgres.connect() as c:
            indexes = c.execute(sa.text("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"))
            index_names = {r[0] for r in indexes}
            assert {"prices_pkey", "alerts_pkey"} <= index_names
            granted = c.execute(
                sa.text("SELECT has_table_privilege(:role, 'prices', 'SELECT')"), {"role": role}
            ).scalar()
            assert granted
    finally:
        with postgres.begin() as c:
            c.execute(sa.text(f"DROP OWNED BY {role}"))
            c.execute(sa.text(f"DROP ROLE {role}"))


# collection health

HADES = Game("Hades", 1145360, None, 3000)


def test_issues_cover_failed_store_zero_price_big_drop_and_missing_game():
    prices = [
        Price(WITCHER.name, "GOG", 0, 15999, 100, "u"),
        Price(HADES.name, "Steam", 499, 7399, 93, "u"),
    ]
    previous = {(WITCHER.name, "GOG"): 15999, (HADES.name, "Steam"): 7399}
    issues = health.find_issues([WITCHER, HADES], prices, {}, previous)
    assert {i.key for i in issues} == {
        "zero_price:GOG:The Witcher 3: Wild Hunt",
        "big_drop:Steam:Hades",
        "missing:Steam:The Witcher 3: Wild Hunt",
    }


def test_normal_sale_and_failed_store_games_are_not_issues():
    prices = [Price(HADES.name, "Steam", 3699, 7399, 50, "u")]  # 50% off is a normal sale
    issues = health.find_issues([WITCHER, HADES], prices, {"GOG": "HTTP 503"}, {(HADES.name, "Steam"): 7399})
    # GOG's games aren't listed one by one: the store failure already covers them.
    assert [i.key for i in issues] == ["store_failed:GOG", "missing:Steam:The Witcher 3: Wild Hunt"]


def test_first_collection_has_no_drop_to_compare():
    issues = health.find_issues([HADES], [Price(HADES.name, "Steam", 99, 7399, 98, "u")], {}, {})
    assert issues == []


def test_prices_before_ignores_the_same_day():
    engine = db.connect(":memory:")
    db.save_prices(engine, [price(5000)], date(2026, 12, 1))
    db.save_prices(engine, [price(4000)], date(2026, 12, 2))
    assert db.prices_before(engine, date(2026, 12, 2)) == {(WITCHER.name, "Steam"): 5000}
    assert db.prices_before(engine, date(2026, 12, 3)) == {(WITCHER.name, "Steam"): 4000}


def discord_recorder(status: int = 204):
    received = []

    def handler(req):
        received.append(json.loads(req.content))
        return httpx.Response(status)

    return received, httpx.MockTransport(handler)


def test_issue_is_reported_once_and_again_after_it_clears(monkeypatch):
    engine = db.connect(":memory:")
    received, mock = discord_recorder()
    monkeypatch.setattr("price_monitor.collect.send_discord", lambda url, payload: send_discord(url, payload, transport=mock))
    failed = [health.Issue("store_failed", "GOG", detail="HTTP 503")]

    report_issues(engine, failed, "https://discord.test/webhook", "en", enabled=True)
    report_issues(engine, failed, "https://discord.test/webhook", "en", enabled=True)  # next day, still failing
    assert len(received) == 1
    assert received[0]["embeds"][0]["description"] == "• GOG failed: HTTP 503"

    report_issues(engine, [], "https://discord.test/webhook", "en", enabled=True)  # recovered
    report_issues(engine, failed, "https://discord.test/webhook", "en", enabled=True)  # failed again
    assert len(received) == 2


def test_unsent_or_disabled_issues_are_tried_again(monkeypatch):
    engine = db.connect(":memory:")
    issue = [health.Issue("missing", "Steam", "Hades")]
    report_issues(engine, issue, "", "en", enabled=True)  # no webhook
    report_issues(engine, issue, "https://discord.test/webhook", "en", enabled=False)  # --no-alert
    assert health.new_issues(engine, issue) == issue

    received, mock = discord_recorder(status=500)
    monkeypatch.setattr("price_monitor.collect.send_discord", lambda url, payload: send_discord(url, payload, transport=mock))
    report_issues(engine, issue, "https://discord.test/webhook", "en", enabled=True)  # Discord refused
    assert health.new_issues(engine, issue) == issue


@pytest.mark.parametrize(
    ("lang", "line"),
    [
        ("en", "• Hades dropped more than 90% on Steam: R$ 73.99 → R$ 4.99"),
        ("pt", "• Hades caiu mais de 90% na Steam: R$ 73,99 → R$ 4,99"),
    ],
)
def test_health_message_follows_language(lang, line):
    issue = health.Issue("big_drop", "Steam", "Hades", 7399, 499)
    assert health.build_health_message([issue], lang)["embeds"][0]["description"] == line
