"""Só endpoints JSON públicos, sem raspar HTML: os robots.txt das duas lojas não os bloqueiam.

O `appdetails` da Steam só aceita vários appids na mesma chamada com `filters=price_overview`.
O catálogo da GOG não filtra por id, por isso a busca é pelo nome e o produto é escolhido pelo slug.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import httpx

from .config import Jogo

USER_AGENT = "monitor-precos/1.0 (projeto pessoal; 1 consulta por dia)"
TIMEOUT = httpx.Timeout(20.0)
STEAM_LOTE = 50


@dataclass(frozen=True)
class Preco:
    jogo: str
    loja: str
    preco_centavos: int
    preco_base_centavos: int
    desconto_pct: int
    url: str
    capa: str | None = None  # só usada no alerta, não vai para o banco


class ErroLoja(Exception):
    pass


def novo_cliente(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )




def coletar_steam(cliente: httpx.Client, jogos: list[Jogo]) -> tuple[list[Preco], list[str]]:
    com_id = [j for j in jogos if j.steam_appid]
    precos: list[Preco] = []
    avisos: list[str] = []
    for i in range(0, len(com_id), STEAM_LOTE):
        lote = com_id[i : i + STEAM_LOTE]
        resp = cliente.get(
            "https://store.steampowered.com/api/appdetails",
            params={
                "appids": ",".join(str(j.steam_appid) for j in lote),
                "cc": "br",
                "filters": "price_overview",
            },
        )
        if resp.status_code != 200:
            raise ErroLoja(f"Steam respondeu HTTP {resp.status_code}")
        dados = resp.json() or {}
        for jogo in lote:
            item = dados.get(str(jogo.steam_appid)) or {}
            preco = _ler_steam(jogo, item)
            if preco is None:
                avisos.append(f"Steam: sem preço para {jogo.nome} (appid {jogo.steam_appid})")
            else:
                precos.append(preco)
    return precos, avisos


def _ler_steam(jogo: Jogo, item: dict) -> Preco | None:
    if not item.get("success"):
        return None
    dados = item.get("data")
    # Para jogos gratuitos a Steam devolve "data": [] em vez de um objeto.
    if not isinstance(dados, dict) or "price_overview" not in dados:
        return None
    po = dados["price_overview"]
    if po.get("currency") != "BRL":
        return None
    return Preco(
        jogo=jogo.nome,
        loja="Steam",
        preco_centavos=int(po["final"]),
        preco_base_centavos=int(po["initial"]),
        desconto_pct=int(po.get("discount_percent") or 0),
        url=f"https://store.steampowered.com/app/{jogo.steam_appid}/",
    )




def coletar_gog(cliente: httpx.Client, jogos: list[Jogo]) -> tuple[list[Preco], list[str]]:
    precos: list[Preco] = []
    avisos: list[str] = []
    for jogo in jogos:
        if not jogo.gog_slug:
            continue
        resp = cliente.get(
            "https://catalog.gog.com/v1/catalog",
            params={
                "limit": 48,
                "query": f"like:{_termo_busca(jogo.nome)}",
                "productType": "in:game,pack",
                "countryCode": "BR",
                "currencyCode": "BRL",
            },
        )
        if resp.status_code != 200:
            raise ErroLoja(f"GOG respondeu HTTP {resp.status_code}")
        produtos = (resp.json() or {}).get("products") or []
        produto = next((p for p in produtos if p.get("slug") == jogo.gog_slug), None)
        preco = _ler_gog(jogo, produto) if produto else None
        if preco is None:
            avisos.append(f"GOG: sem preço para {jogo.nome} (slug {jogo.gog_slug})")
        else:
            precos.append(preco)
    return precos, avisos


def _termo_busca(nome: str) -> str:
    for sep in (":", " - "):
        nome = nome.split(sep)[0]
    return nome.strip()


def _ler_gog(jogo: Jogo, produto: dict) -> Preco | None:
    preco = produto.get("price") or {}
    final = (preco.get("finalMoney") or {})
    base = (preco.get("baseMoney") or {})
    if final.get("currency") != "BRL" or final.get("amount") is None:
        return None
    final_c = _centavos(final["amount"])
    base_c = _centavos(base.get("amount", final["amount"]))
    desconto = round((1 - final_c / base_c) * 100) if base_c and final_c < base_c else 0
    return Preco(
        jogo=jogo.nome,
        loja="GOG",
        preco_centavos=final_c,
        preco_base_centavos=base_c,
        desconto_pct=desconto,
        url=f"https://www.gog.com/pt/game/{jogo.gog_slug}",
        capa=produto.get("coverHorizontal"),
    )


def _centavos(valor: str | float) -> int:
    return int((Decimal(str(valor)) * 100).to_integral_value())


def capa_steam(cliente: httpx.Client, appid: int) -> str:
    """Uma chamada por jogo: o filtro "basic" não aceita vários appids de uma vez, por isso só é usado no alerta."""
    padrao = f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
    try:
        resp = cliente.get(
            "https://store.steampowered.com/api/appdetails",
            params={"appids": appid, "cc": "br", "filters": "basic"},
        )
        dados = (resp.json() or {}).get(str(appid)) or {}
        # Jogos novos têm a imagem num caminho com hash; o caminho fixo serve de reserva.
        return (dados.get("data") or {}).get("header_image") or padrao
    except (httpx.HTTPError, ValueError, AttributeError):
        return padrao


LOJAS = {
    "Steam": coletar_steam,
    "GOG": coletar_gog,
}
