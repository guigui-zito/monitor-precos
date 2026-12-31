"""Public JSON endpoints only, no HTML scraping: neither store's robots.txt blocks them.

Steam's `appdetails` only accepts several appids in one call with `filters=price_overview`.
GOG's catalog can't filter by id, so the search is by name and the product is picked by slug.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import httpx

from .config import Game

USER_AGENT = "price-monitor/1.0 (personal project; 1 request per day)"
TIMEOUT = httpx.Timeout(20.0)
STEAM_BATCH = 50


@dataclass(frozen=True)
class Price:
    game: str
    store: str
    price_cents: int
    base_price_cents: int
    discount_pct: int
    url: str
    cover: str | None = None  # only used by the alert, never stored


class StoreError(Exception):
    pass


def describe_error(e: Exception) -> str:
    """Parsing errors such as KeyError('final') say nothing on their own."""
    if isinstance(e, (StoreError, httpx.HTTPError)):
        return str(e) or type(e).__name__
    return f"unexpected response: {type(e).__name__}: {e}"


def new_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


def fetch_steam(client: httpx.Client, games: list[Game]) -> tuple[list[Price], list[str]]:
    with_id = [g for g in games if g.steam_appid]
    prices: list[Price] = []
    warnings: list[str] = []
    for i in range(0, len(with_id), STEAM_BATCH):
        batch = with_id[i : i + STEAM_BATCH]
        resp = client.get(
            "https://store.steampowered.com/api/appdetails",
            params={
                "appids": ",".join(str(g.steam_appid) for g in batch),
                "cc": "br",
                "filters": "price_overview",
            },
        )
        if resp.status_code != 200:
            raise StoreError(f"Steam returned HTTP {resp.status_code}")
        data = resp.json() or {}
        for game in batch:
            price = _parse_steam(game, data.get(str(game.steam_appid)) or {})
            if price is None:
                warnings.append(f"Steam: no price for {game.name} (appid {game.steam_appid})")
            else:
                prices.append(price)
    return prices, warnings


def _parse_steam(game: Game, item: dict) -> Price | None:
    if not item.get("success"):
        return None
    data = item.get("data")
    # For free games Steam returns "data": [] instead of an object.
    if not isinstance(data, dict) or "price_overview" not in data:
        return None
    po = data["price_overview"]
    if po.get("currency") != "BRL":
        return None
    return Price(
        game=game.name,
        store="Steam",
        price_cents=int(po["final"]),
        base_price_cents=int(po["initial"]),
        discount_pct=int(po.get("discount_percent") or 0),
        url=f"https://store.steampowered.com/app/{game.steam_appid}/",
    )


def fetch_gog(client: httpx.Client, games: list[Game]) -> tuple[list[Price], list[str]]:
    """One request per game, so one failure only costs that game. Raises if every request failed."""
    prices: list[Price] = []
    warnings: list[str] = []
    errors: list[str] = []
    answered = False
    for game in games:
        if not game.gog_slug:
            continue
        try:
            price = _fetch_gog_game(client, game)
        except Exception as e:
            errors.append(describe_error(e))
            warnings.append(f"GOG: {game.name} failed ({errors[-1]})")
            continue
        answered = True
        if price is None:
            warnings.append(f"GOG: no price for {game.name} (slug {game.gog_slug})")
        else:
            prices.append(price)
    if errors and not answered:
        raise StoreError(errors[-1])
    return prices, warnings


def _fetch_gog_game(client: httpx.Client, game: Game) -> Price | None:
    resp = client.get(
        "https://catalog.gog.com/v1/catalog",
        params={
            "limit": 48,
            "query": f"like:{_search_term(game.name)}",
            "productType": "in:game,pack",
            "countryCode": "BR",
            "currencyCode": "BRL",
        },
    )
    if resp.status_code != 200:
        raise StoreError(f"GOG returned HTTP {resp.status_code}")
    products = (resp.json() or {}).get("products") or []
    product = next((p for p in products if p.get("slug") == game.gog_slug), None)
    return _parse_gog(game, product) if product else None


def _search_term(name: str) -> str:
    for sep in (":", " - "):
        name = name.split(sep)[0]
    return name.strip()


def _parse_gog(game: Game, product: dict) -> Price | None:
    price = product.get("price") or {}
    final = price.get("finalMoney") or {}
    base = price.get("baseMoney") or {}
    if final.get("currency") != "BRL" or final.get("amount") is None:
        return None
    final_c = _cents(final["amount"])
    base_c = _cents(base.get("amount", final["amount"]))
    discount = round((1 - final_c / base_c) * 100) if base_c and final_c < base_c else 0
    return Price(
        game=game.name,
        store="GOG",
        price_cents=final_c,
        base_price_cents=base_c,
        discount_pct=discount,
        url=f"https://www.gog.com/game/{game.gog_slug}",
        cover=product.get("coverHorizontal"),
    )


def _cents(value: str | float) -> int:
    return int((Decimal(str(value)) * 100).to_integral_value())


def steam_cover(client: httpx.Client, appid: int) -> str:
    """One call per game: the "basic" filter doesn't accept several appids at once, so it's only used for alerts."""
    fallback = f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
    try:
        resp = client.get(
            "https://store.steampowered.com/api/appdetails",
            params={"appids": appid, "cc": "br", "filters": "basic"},
        )
        data = (resp.json() or {}).get(str(appid)) or {}
        # Newer games keep the image under a hashed path; the fixed path is the fallback.
        return (data.get("data") or {}).get("header_image") or fallback
    except (httpx.HTTPError, ValueError, AttributeError):
        return fallback


STORES = {
    "Steam": fetch_steam,
    "GOG": fetch_gog,
}
