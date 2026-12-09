"""Regra do alerta: avisa quando o preço fica abaixo ou igual ao limite do jogo. Depois do aviso,
só avisa de novo para a mesma loja se o preço cair ainda mais, ou se ele tiver
voltado para acima do limite e cruzado o limite outra vez.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

import httpx

from . import banco
from .config import Jogo
from .lojas import Preco


@dataclass(frozen=True)
class Aviso:
    jogo: Jogo
    preco: Preco


def deve_avisar(con: sqlite3.Connection, jogo: Jogo, preco: Preco, dia: date) -> bool:
    limite = jogo.limite_centavos
    if limite is None or preco.preco_centavos > limite:
        return False
    anterior = banco.ultimo_alerta(con, jogo.nome, preco.loja)
    if anterior is None:
        return True
    if anterior["dia"] == dia.isoformat():
        return preco.preco_centavos < anterior["preco_centavos"]
    if preco.preco_centavos < anterior["preco_centavos"]:
        return True
    voltou_a_subir = con.execute(
        """
        SELECT 1 FROM precos
        WHERE jogo = ? AND loja = ? AND dia > ? AND dia < ? AND preco_centavos > ?
        LIMIT 1
        """,
        (jogo.nome, preco.loja, anterior["dia"], dia.isoformat(), limite),
    ).fetchone()
    return voltou_a_subir is not None


def reais(centavos: int) -> str:
    inteiro, cent = divmod(centavos, 100)
    return f"R$ {inteiro:,}".replace(",", ".") + f",{cent:02d}"


def montar_mensagem(avisos: list[Aviso]) -> dict:
    embeds = []
    for a in avisos[:10]:  # o Discord aceita até 10 embeds por mensagem
        p = a.preco
        linhas = [f"**{reais(p.preco_centavos)}** na {p.loja}"]
        if p.desconto_pct:
            linhas.append(f"de {reais(p.preco_base_centavos)} (-{p.desconto_pct}%)")
        linhas.append(f"Seu limite: {reais(a.jogo.limite_centavos or 0)}")
        embeds.append(
            {
                "title": f"{a.jogo.nome} abaixo do limite",
                "url": p.url,
                "description": "\n".join(linhas),
                "color": 0x2E9D5B,
            }
        )
    conteudo = f"{len(avisos)} jogo(s) abaixo do limite" if len(avisos) > 1 else None
    msg: dict = {"username": "Monitor de preços", "embeds": embeds}
    if conteudo:
        msg["content"] = conteudo
    return msg


def enviar_discord(webhook_url: str, payload: dict, transport: httpx.BaseTransport | None = None) -> None:
    with httpx.Client(timeout=15.0, transport=transport) as cliente:
        resp = cliente.post(webhook_url, json=payload)
    if resp.status_code not in (200, 204):
        raise RuntimeError(f"Discord recusou o aviso: HTTP {resp.status_code} {resp.text[:200]}")
