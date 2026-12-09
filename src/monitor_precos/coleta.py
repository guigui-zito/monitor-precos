"""Comando `coletar`: busca os preços do dia, grava no banco e envia os alertas."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from datetime import date

import httpx

from . import banco
from .alerta import Aviso, deve_avisar, enviar_discord, montar_mensagem, reais
from .config import carregar_env, carregar_jogos, descrever_destino, destino_banco
from .lojas import LOJAS, ErroLoja, Preco, capa_steam, novo_cliente


def coletar_tudo(cliente: httpx.Client, jogos) -> tuple[list[Preco], list[str]]:
    """Uma loja fora do ar vira aviso e não impede as outras."""
    precos: list[Preco] = []
    avisos: list[str] = []
    for nome, coletar in LOJAS.items():
        try:
            p, a = coletar(cliente, jogos)
        except (ErroLoja, httpx.HTTPError, ValueError) as e:
            avisos.append(f"{nome}: falhou ({e})")
            continue
        precos.extend(p)
        avisos.extend(a)
    return precos, avisos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="coletar", description=__doc__)
    parser.add_argument("--sem-alerta", action="store_true", help="só coleta e grava, sem avisar no Discord")
    parser.add_argument("--testar-alerta", action="store_true", help="envia uma mensagem de teste ao Discord e sai")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    carregar_env()
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()

    if args.testar_alerta:
        if not webhook:
            print("Defina DISCORD_WEBHOOK_URL no arquivo .env (veja .env.example).")
            return 2
        enviar_discord(webhook, {"username": "Monitor de preços", "content": "Teste do monitor de preços: o alerta está funcionando."})
        print("Mensagem de teste enviada ao Discord.")
        return 0

    jogos = carregar_jogos()
    hoje = date.today()
    with novo_cliente() as cliente:
        precos, avisos_coleta = coletar_tudo(cliente, jogos)

    destino = descrever_destino(destino_banco())
    con = banco.conectar(destino_banco())
    if banco.eh_exemplo(con):
        print(f"{destino} contém dados de exemplo; use outro banco para dados reais.")
        return 2

    # Decide os alertas antes de gravar o dia, para comparar com o histórico anterior.
    por_nome = {j.nome: j for j in jogos}
    alertas = [Aviso(por_nome[p.jogo], p) for p in precos if deve_avisar(con, por_nome[p.jogo], p, hoje)]
    banco.salvar(con, precos, hoje)
    if alertas and not args.sem_alerta:
        with novo_cliente() as cliente:
            alertas = [
                Aviso(a.jogo, replace(a.preco, capa=capa_steam(cliente, a.jogo.steam_appid)))
                if a.preco.capa is None and a.preco.loja == "Steam" and a.jogo.steam_appid
                else a
                for a in alertas
            ]

    print(f"{hoje:%d/%m/%Y}: {len(precos)} preços gravados em {destino}")
    for p in sorted(precos, key=lambda p: (p.jogo, p.loja)):
        desc = f"  (-{p.desconto_pct}%)" if p.desconto_pct else ""
        print(f"  {p.jogo:<34} {p.loja:<6} {reais(p.preco_centavos):>12}{desc}")
    for a in avisos_coleta:
        print(f"  aviso: {a}")

    if alertas and not args.sem_alerta:
        if not webhook:
            print(f"{len(alertas)} jogo(s) abaixo do limite, mas DISCORD_WEBHOOK_URL não está definido.")
        else:
            try:
                enviar_discord(webhook, montar_mensagem(alertas))
            except (httpx.HTTPError, RuntimeError) as e:
                print(f"Falha ao enviar o alerta: {e}")
                return 1
            for a in alertas:
                banco.registrar_alerta(con, a.jogo.nome, a.preco.loja, hoje, a.preco.preco_centavos)
            print(f"Alerta enviado ao Discord: {', '.join(f'{a.jogo.nome} ({a.preco.loja})' for a in alertas)}")
    elif not alertas:
        print("Nenhum jogo novo abaixo do limite.")

    con.dispose()
    return 0 if precos else 1


if __name__ == "__main__":
    raise SystemExit(main())
