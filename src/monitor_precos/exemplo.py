"""Comando `gerar-exemplo`: cria dados/exemplo.db com 90 dias de histórico SIMULADO.

Serve para demonstrar o dashboard antes de existir histórico real. Os preços partem
dos últimos preços reais coletados (se houver) e recebem promoções inventadas.
O banco fica marcado como exemplo e o dashboard mostra um aviso bem visível.
"""

from __future__ import annotations

import random
import sys
from datetime import date, timedelta

from . import banco
from .config import BANCO_EXEMPLO, carregar_jogos, caminho_banco
from .lojas import Preco

DIAS = 90
PROMOCOES = [(0.25, 7), (0.40, 10), (0.50, 5), (0.60, 14), (0.75, 4)]  # (desconto, duração)


def precos_base() -> dict[tuple[str, str], tuple[int, str]]:
    real = caminho_banco()
    if not real.exists():
        return {}
    con = banco.conectar(real)
    linhas = con.execute(
        """
        SELECT jogo, loja, preco_base_centavos, url FROM precos p
        WHERE dia = (SELECT MAX(dia) FROM precos q WHERE q.jogo = p.jogo AND q.loja = p.loja)
        """
    ).fetchall()
    con.close()
    return {(r["jogo"], r["loja"]): (r["preco_base_centavos"], r["url"]) for r in linhas}


def simular(base: int, rng: random.Random, promo_no_ultimo_dia: bool = False) -> list[tuple[int, int]]:
    serie = []
    desconto, restante = 0.0, 0
    for dia in range(DIAS):
        if promo_no_ultimo_dia and dia == DIAS - 1:
            desconto, restante = rng.choice(PROMOCOES[1:])
        elif restante == 0:
            desconto = 0.0
            if rng.random() < 0.05:
                desconto, restante = rng.choice(PROMOCOES)
        else:
            restante -= 1
        preco = round(base * (1 - desconto) / 10) * 10 - 1 if desconto else base
        serie.append((max(preco, 0), round(desconto * 100)))
    return serie


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rng = random.Random(42)
    jogos = carregar_jogos()
    reais = precos_base()
    hoje = date.today()

    if BANCO_EXEMPLO.exists():
        BANCO_EXEMPLO.unlink()
    con = banco.conectar(BANCO_EXEMPLO)
    banco.marcar_exemplo(con)

    total = 0
    for jogo in jogos:
        for loja, tem in (("Steam", jogo.steam_appid), ("GOG", jogo.gog_slug)):
            if not tem:
                continue
            base, url = reais.get((jogo.nome, loja), (rng.choice([3999, 5999, 7999, 12999, 19999]), "https://example.com"))
            # Algumas promoções começam no último dia para o painel de quedas ter o que mostrar.
            for i, (preco, desc) in enumerate(simular(base, rng, promo_no_ultimo_dia=rng.random() < 0.3)):
                dia = hoje - timedelta(days=DIAS - 1 - i)
                banco.salvar(con, [Preco(jogo.nome, loja, preco, base, desc, url)], dia)
                total += 1
    con.close()
    print(f"{total} preços SIMULADOS gravados em {BANCO_EXEMPLO} (marcado como dados de exemplo).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
