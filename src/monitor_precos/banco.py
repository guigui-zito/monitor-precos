from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from .lojas import Preco

ESQUEMA = """
CREATE TABLE IF NOT EXISTS precos (
    jogo                TEXT    NOT NULL,
    loja                TEXT    NOT NULL,
    dia                 TEXT    NOT NULL,  -- AAAA-MM-DD
    preco_centavos      INTEGER NOT NULL CHECK (preco_centavos >= 0),
    preco_base_centavos INTEGER NOT NULL CHECK (preco_base_centavos >= 0),
    desconto_pct        INTEGER NOT NULL DEFAULT 0,
    url                 TEXT    NOT NULL,
    coletado_em         TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (jogo, loja, dia)
);

CREATE TABLE IF NOT EXISTS alertas (
    jogo           TEXT    NOT NULL,
    loja           TEXT    NOT NULL,
    dia            TEXT    NOT NULL,
    preco_centavos INTEGER NOT NULL,
    enviado_em     TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (jogo, loja, dia)
);

CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""


def conectar(caminho: Path | str) -> sqlite3.Connection:
    if str(caminho) != ":memory:":
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    return con


def salvar(con: sqlite3.Connection, precos: list[Preco], dia: date) -> int:
    """Rodar de novo no mesmo dia sobrescreve o preço do dia, não duplica."""
    with con:
        con.executemany(
            """
            INSERT INTO precos (jogo, loja, dia, preco_centavos, preco_base_centavos, desconto_pct, url)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (jogo, loja, dia) DO UPDATE SET
                preco_centavos      = excluded.preco_centavos,
                preco_base_centavos = excluded.preco_base_centavos,
                desconto_pct        = excluded.desconto_pct,
                url                 = excluded.url,
                coletado_em         = datetime('now', 'localtime')
            """,
            [
                (p.jogo, p.loja, dia.isoformat(), p.preco_centavos, p.preco_base_centavos, p.desconto_pct, p.url)
                for p in precos
            ],
        )
    return len(precos)


def historico(con: sqlite3.Connection, jogo: str, loja: str) -> list[sqlite3.Row]:
    return con.execute(
        "SELECT dia, preco_centavos FROM precos WHERE jogo = ? AND loja = ? ORDER BY dia",
        (jogo, loja),
    ).fetchall()


def ultimo_alerta(con: sqlite3.Connection, jogo: str, loja: str) -> sqlite3.Row | None:
    return con.execute(
        "SELECT dia, preco_centavos FROM alertas WHERE jogo = ? AND loja = ? ORDER BY dia DESC LIMIT 1",
        (jogo, loja),
    ).fetchone()


def registrar_alerta(con: sqlite3.Connection, jogo: str, loja: str, dia: date, preco_centavos: int) -> None:
    with con:
        con.execute(
            "INSERT OR REPLACE INTO alertas (jogo, loja, dia, preco_centavos) VALUES (?, ?, ?, ?)",
            (jogo, loja, dia.isoformat(), preco_centavos),
        )


def marcar_exemplo(con: sqlite3.Connection) -> None:
    with con:
        con.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES ('dados_de_exemplo', 'sim')")


def eh_exemplo(con: sqlite3.Connection) -> bool:
    linha = con.execute("SELECT valor FROM meta WHERE chave = 'dados_de_exemplo'").fetchone()
    return bool(linha and linha["valor"] == "sim")
