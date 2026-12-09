"""SQLite localmente e nos testes; PostgreSQL (Neon) na nuvem. O SQL aqui precisa rodar nos dois."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

from .lojas import Preco

ESQUEMA = [
    """
    CREATE TABLE IF NOT EXISTS precos (
        jogo                TEXT    NOT NULL,
        loja                TEXT    NOT NULL,
        dia                 TEXT    NOT NULL,  -- AAAA-MM-DD, igual nos dois bancos
        preco_centavos      INTEGER NOT NULL CHECK (preco_centavos >= 0),
        preco_base_centavos INTEGER NOT NULL CHECK (preco_base_centavos >= 0),
        desconto_pct        INTEGER NOT NULL DEFAULT 0,
        url                 TEXT    NOT NULL,
        coletado_em         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (jogo, loja, dia)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS alertas (
        jogo           TEXT    NOT NULL,
        loja           TEXT    NOT NULL,
        dia            TEXT    NOT NULL,
        preco_centavos INTEGER NOT NULL,
        enviado_em     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (jogo, loja, dia)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS meta (
        chave TEXT PRIMARY KEY,
        valor TEXT NOT NULL
    )
    """,
]


def url_do_banco(destino: str | Path) -> str:
    destino = str(destino)
    if destino == ":memory:":
        return "sqlite://"
    # O Neon entrega "postgresql://...", que no SQLAlchemy cairia no psycopg2, não instalado.
    for prefixo in ("postgresql://", "postgres://"):
        if destino.startswith(prefixo):
            return "postgresql+psycopg://" + destino[len(prefixo) :]
    if "://" in destino:
        return destino
    Path(destino).parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{Path(destino).as_posix()}"


def conectar(destino: str | Path, criar_tabelas: bool = True) -> Engine:
    url = url_do_banco(destino)
    if url == "sqlite://":
        # Sem StaticPool cada conexão abriria um banco em memória novo e vazio.
        engine = sa.create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
    else:
        engine = sa.create_engine(url, pool_pre_ping=True)
    if criar_tabelas:
        with engine.begin() as c:
            for comando in ESQUEMA:
                c.execute(sa.text(comando))
    return engine


def eh_postgres(engine: Engine) -> bool:
    return engine.dialect.name == "postgresql"


def salvar(engine: Engine, precos: list[Preco], dia: date) -> int:
    """Rodar de novo no mesmo dia sobrescreve o preço do dia, não duplica."""
    if not precos:
        return 0
    with engine.begin() as c:
        c.execute(
            sa.text(
                """
                INSERT INTO precos (jogo, loja, dia, preco_centavos, preco_base_centavos, desconto_pct, url)
                VALUES (:jogo, :loja, :dia, :preco, :base, :desconto, :url)
                ON CONFLICT (jogo, loja, dia) DO UPDATE SET
                    preco_centavos      = excluded.preco_centavos,
                    preco_base_centavos = excluded.preco_base_centavos,
                    desconto_pct        = excluded.desconto_pct,
                    url                 = excluded.url,
                    coletado_em         = CURRENT_TIMESTAMP
                """
            ),
            [
                {
                    "jogo": p.jogo,
                    "loja": p.loja,
                    "dia": dia.isoformat(),
                    "preco": p.preco_centavos,
                    "base": p.preco_base_centavos,
                    "desconto": p.desconto_pct,
                    "url": p.url,
                }
                for p in precos
            ],
        )
    return len(precos)


def historico(engine: Engine, jogo: str, loja: str) -> list[dict]:
    with engine.connect() as c:
        return [
            dict(r)
            for r in c.execute(
                sa.text("SELECT dia, preco_centavos FROM precos WHERE jogo = :jogo AND loja = :loja ORDER BY dia"),
                {"jogo": jogo, "loja": loja},
            ).mappings()
        ]


def ultimo_alerta(engine: Engine, jogo: str, loja: str) -> dict | None:
    with engine.connect() as c:
        linha = c.execute(
            sa.text(
                "SELECT dia, preco_centavos FROM alertas WHERE jogo = :jogo AND loja = :loja ORDER BY dia DESC LIMIT 1"
            ),
            {"jogo": jogo, "loja": loja},
        ).mappings().first()
    return dict(linha) if linha else None


def subiu_acima_de(engine: Engine, jogo: str, loja: str, depois_de: str, antes_de: str, limite: int) -> bool:
    with engine.connect() as c:
        return (
            c.execute(
                sa.text(
                    """
                    SELECT 1 FROM precos
                    WHERE jogo = :jogo AND loja = :loja AND dia > :depois AND dia < :antes AND preco_centavos > :limite
                    LIMIT 1
                    """
                ),
                {"jogo": jogo, "loja": loja, "depois": depois_de, "antes": antes_de, "limite": limite},
            ).first()
            is not None
        )


def registrar_alerta(engine: Engine, jogo: str, loja: str, dia: date, preco_centavos: int) -> None:
    with engine.begin() as c:
        c.execute(
            sa.text(
                """
                INSERT INTO alertas (jogo, loja, dia, preco_centavos) VALUES (:jogo, :loja, :dia, :preco)
                ON CONFLICT (jogo, loja, dia) DO UPDATE SET
                    preco_centavos = excluded.preco_centavos,
                    enviado_em     = CURRENT_TIMESTAMP
                """
            ),
            {"jogo": jogo, "loja": loja, "dia": dia.isoformat(), "preco": preco_centavos},
        )


def marcar_exemplo(engine: Engine) -> None:
    with engine.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO meta (chave, valor) VALUES ('dados_de_exemplo', 'sim') "
                "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor"
            )
        )


def eh_exemplo(engine: Engine) -> bool:
    with engine.connect() as c:
        valor = c.execute(sa.text("SELECT valor FROM meta WHERE chave = 'dados_de_exemplo'")).scalar()
    return valor == "sim"


def ultimos_precos_base(engine: Engine) -> dict[tuple[str, str], tuple[int, str]]:
    with engine.connect() as c:
        linhas = c.execute(
            sa.text(
                """
                SELECT jogo, loja, preco_base_centavos, url FROM precos p
                WHERE dia = (SELECT MAX(dia) FROM precos q WHERE q.jogo = p.jogo AND q.loja = p.loja)
                """
            )
        ).mappings()
        return {(r["jogo"], r["loja"]): (r["preco_base_centavos"], r["url"]) for r in linhas}
