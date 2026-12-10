"""SQLite locally and in tests; PostgreSQL (Neon) in the cloud. Every statement here must run on both."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.pool import StaticPool

from .stores import Price

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS prices (
        game             TEXT    NOT NULL,
        store            TEXT    NOT NULL,
        day              TEXT    NOT NULL,  -- YYYY-MM-DD, same on both databases
        price_cents      INTEGER NOT NULL CHECK (price_cents >= 0),
        base_price_cents INTEGER NOT NULL CHECK (base_price_cents >= 0),
        discount_pct     INTEGER NOT NULL DEFAULT 0,
        url              TEXT    NOT NULL,
        collected_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (game, store, day)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS alerts (
        game        TEXT    NOT NULL,
        store       TEXT    NOT NULL,
        day         TEXT    NOT NULL,
        price_cents INTEGER NOT NULL,
        sent_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (game, store, day)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS meta (
        name  TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
]

# The first version of the project used Portuguese names. Renaming in place keeps the history
# and the grants of the read-only dashboard role, which follow the table, not its name.
LEGACY_RENAMES = {
    ("precos", "prices"): {
        "jogo": "game",
        "loja": "store",
        "dia": "day",
        "preco_centavos": "price_cents",
        "preco_base_centavos": "base_price_cents",
        "desconto_pct": "discount_pct",
        "coletado_em": "collected_at",
    },
    ("alertas", "alerts"): {
        "jogo": "game",
        "loja": "store",
        "dia": "day",
        "preco_centavos": "price_cents",
        "enviado_em": "sent_at",
    },
    ("meta", "meta"): {"chave": "name", "valor": "value"},
}


def database_url(target: str | Path) -> str:
    target = str(target)
    if target == ":memory:":
        return "sqlite://"
    # Neon hands out "postgresql://...", which SQLAlchemy would map to psycopg2 (not installed).
    for prefix in ("postgresql://", "postgres://"):
        if target.startswith(prefix):
            return "postgresql+psycopg://" + target[len(prefix) :]
    if "://" in target:
        return target
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{Path(target).as_posix()}"


def connect(target: str | Path, create_tables: bool = True) -> Engine:
    """With create_tables=False nothing is written, so a read-only role can use it."""
    url = database_url(target)
    if url == "sqlite://":
        # Without StaticPool every connection would open a new, empty in-memory database.
        engine = sa.create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
    else:
        engine = sa.create_engine(url, pool_pre_ping=True)
    if create_tables:
        with engine.begin() as c:
            migrate_legacy_schema(c)
            for statement in SCHEMA:
                c.execute(sa.text(statement))
    return engine


def migrate_legacy_schema(c: Connection) -> list[str]:
    """Renames the Portuguese tables and columns in place. Idempotent; returns what it changed."""
    inspector = sa.inspect(c)
    tables = set(inspector.get_table_names())
    changes: list[str] = []
    for (old, new), columns in LEGACY_RENAMES.items():
        if old not in tables or (old != new and new in tables):
            continue
        if old != new:
            c.execute(sa.text(f"ALTER TABLE {old} RENAME TO {new}"))
            if c.dialect.name == "postgresql":
                c.execute(sa.text(f"ALTER INDEX IF EXISTS {old}_pkey RENAME TO {new}_pkey"))
            changes.append(f"{old} -> {new}")
        existing = {col["name"] for col in sa.inspect(c).get_columns(new)}
        for old_col, new_col in columns.items():
            if old_col in existing:
                c.execute(sa.text(f"ALTER TABLE {new} RENAME COLUMN {old_col} TO {new_col}"))
                changes.append(f"{new}.{old_col} -> {new_col}")
    return changes


def save_prices(engine: Engine, prices: list[Price], day: date) -> int:
    """Running again on the same day overwrites that day's price instead of duplicating it."""
    if not prices:
        return 0
    with engine.begin() as c:
        c.execute(
            sa.text(
                """
                INSERT INTO prices (game, store, day, price_cents, base_price_cents, discount_pct, url)
                VALUES (:game, :store, :day, :price, :base, :discount, :url)
                ON CONFLICT (game, store, day) DO UPDATE SET
                    price_cents      = excluded.price_cents,
                    base_price_cents = excluded.base_price_cents,
                    discount_pct     = excluded.discount_pct,
                    url              = excluded.url,
                    collected_at     = CURRENT_TIMESTAMP
                """
            ),
            [
                {
                    "game": p.game,
                    "store": p.store,
                    "day": day.isoformat(),
                    "price": p.price_cents,
                    "base": p.base_price_cents,
                    "discount": p.discount_pct,
                    "url": p.url,
                }
                for p in prices
            ],
        )
    return len(prices)


def history(engine: Engine, game: str, store: str) -> list[dict]:
    with engine.connect() as c:
        rows = c.execute(
            sa.text("SELECT day, price_cents FROM prices WHERE game = :game AND store = :store ORDER BY day"),
            {"game": game, "store": store},
        ).mappings()
        return [dict(r) for r in rows]


def last_alert(engine: Engine, game: str, store: str) -> dict | None:
    with engine.connect() as c:
        row = c.execute(
            sa.text("SELECT day, price_cents FROM alerts WHERE game = :game AND store = :store ORDER BY day DESC LIMIT 1"),
            {"game": game, "store": store},
        ).mappings().first()
    return dict(row) if row else None


def rose_above(engine: Engine, game: str, store: str, after: str, before: str, threshold: int) -> bool:
    with engine.connect() as c:
        row = c.execute(
            sa.text(
                """
                SELECT 1 FROM prices
                WHERE game = :game AND store = :store AND day > :after AND day < :before AND price_cents > :threshold
                LIMIT 1
                """
            ),
            {"game": game, "store": store, "after": after, "before": before, "threshold": threshold},
        ).first()
    return row is not None


def record_alert(engine: Engine, game: str, store: str, day: date, price_cents: int) -> None:
    with engine.begin() as c:
        c.execute(
            sa.text(
                """
                INSERT INTO alerts (game, store, day, price_cents) VALUES (:game, :store, :day, :price)
                ON CONFLICT (game, store, day) DO UPDATE SET
                    price_cents = excluded.price_cents,
                    sent_at     = CURRENT_TIMESTAMP
                """
            ),
            {"game": game, "store": store, "day": day.isoformat(), "price": price_cents},
        )


def get_meta(engine: Engine, name: str) -> str | None:
    with engine.connect() as c:
        return c.execute(sa.text("SELECT value FROM meta WHERE name = :name"), {"name": name}).scalar()


def set_meta(engine: Engine, name: str, value: str) -> None:
    with engine.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO meta (name, value) VALUES (:name, :value) "
                "ON CONFLICT (name) DO UPDATE SET value = excluded.value"
            ),
            {"name": name, "value": value},
        )


def mark_as_sample(engine: Engine) -> None:
    set_meta(engine, "sample_data", "yes")


def is_sample(engine: Engine) -> bool:
    return get_meta(engine, "sample_data") == "yes"


def prices_before(engine: Engine, day: date) -> dict[tuple[str, str], int]:
    """Latest stored price of each game and store strictly before `day`."""
    with engine.connect() as c:
        rows = c.execute(
            sa.text(
                """
                SELECT game, store, price_cents FROM prices p
                WHERE day = (SELECT MAX(day) FROM prices q
                             WHERE q.game = p.game AND q.store = p.store AND q.day < :day)
                """
            ),
            {"day": day.isoformat()},
        ).mappings()
        return {(r["game"], r["store"]): r["price_cents"] for r in rows}


def latest_base_prices(engine: Engine) -> dict[tuple[str, str], tuple[int, str]]:
    with engine.connect() as c:
        rows = c.execute(
            sa.text(
                """
                SELECT game, store, base_price_cents, url FROM prices p
                WHERE day = (SELECT MAX(day) FROM prices q WHERE q.game = p.game AND q.store = p.store)
                """
            )
        ).mappings()
        return {(r["game"], r["store"]): (r["base_price_cents"], r["url"]) for r in rows}
