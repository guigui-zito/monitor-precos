from __future__ import annotations

from datetime import date, datetime

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Game price monitor",
        "language": "Language",
        "source": "Source",
        "source_real": "Real collection",
        "source_sample": "Sample data (simulated)",
        "no_real_db": "Real collection unavailable: DATABASE_URL is not set in the app's Secrets.",
        "no_data": "No data yet. Run `collect.bat` (or `generate-sample.bat` for simulated data).",
        "sample_warning": "**SAMPLE DATA.** The history below is simulated to demonstrate the dashboard; "
        "starting prices come from the real collection, the sales are made up.",
        "empty_db": "The database is empty.",
        "caption": "Steam and GOG, prices in BRL · {days} day(s) of history · last collected on {last}",
        "short_history": "Real collection started on {first}. To see the dashboard with a long history, "
        "pick the sample data in the sidebar.",
        "games_tracked": "Games tracked",
        "drops_last_run": "Drops in the last run",
        "below_threshold": "Below your threshold",
        "biggest_discount": "Biggest discount now",
        "deals": "Current deals",
        "no_deals": "No price is at or below your threshold in the last run.",
        "outdated": "No collection since {last}: the prices below may be out of date.",
        "col_price": "Price",
        "col_base_price": "Regular price",
        "col_discount": "Discount",
        "price_drops": "Price drops",
        "no_drops": "No price dropped in the last run.",
        "col_game": "Game",
        "col_store": "Store",
        "col_before": "Before",
        "col_now": "Now",
        "col_drop": "Drop",
        "col_lowest_ever": "Lowest ever",
        "col_link": "Link",
        "open": "open",
        "yes": "yes",
        "cheapest": "Where it's cheapest",
        "col_cheapest_at": "Cheapest at",
        "col_difference": "Difference",
        "col_historical_low": "Historical low",
        "col_threshold": "Your threshold",
        "col_below_threshold": "Below threshold",
        "history": "History",
        "game": "Game",
        "day": "Day",
        "price": "Price",
        "price_axis": "Price (R$)",
        "discount": "Discount %",
        "your_threshold": "your threshold {value}",
        "loading": "Loading prices...",
        # Discord alert
        "alert_price": "**{price}** on {store}",
        "alert_was": "was {price} (-{pct}%)",
        "alert_many": "{n} games below threshold",
        "alert_bot": "Price monitor",
        "alert_test": "Price monitor test: alerts are working.",
        # Collection health
        "issues_title": "Collection issues",
        "issue_store_failed": "{store} failed: {detail}",
        "issue_zero_price": "{game} came back at {now} on {store}",
        "issue_big_drop": "{game} dropped more than 90% on {store}: {before} → {now}",
        "issue_missing": "{game} is missing from {store}",
    },
    "pt": {
        "title": "Monitor de preços de jogos",
        "language": "Idioma",
        "source": "Fonte",
        "source_real": "Coleta real",
        "source_sample": "Dados de exemplo (simulados)",
        "no_real_db": "Coleta real indisponível: DATABASE_URL não está definido nos Secrets do app.",
        "no_data": "Ainda não há dados. Rode `collect.bat` (ou `generate-sample.bat` para dados simulados).",
        "sample_warning": "**DADOS DE EXEMPLO.** O histórico abaixo é simulado para demonstrar o painel; "
        "os preços de partida vêm da coleta real, as promoções são inventadas.",
        "empty_db": "O banco está vazio.",
        "caption": "Steam e GOG, preços em reais · {days} dia(s) de histórico · última coleta em {last}",
        "short_history": "A coleta real começou em {first}. Para ver o painel com um histórico longo, "
        "escolha os dados de exemplo na barra lateral.",
        "games_tracked": "Jogos monitorados",
        "drops_last_run": "Quedas na última coleta",
        "below_threshold": "Abaixo do seu limite",
        "biggest_discount": "Maior desconto agora",
        "deals": "Ofertas do momento",
        "no_deals": "Nenhum preço está no seu limite ou abaixo dele na última coleta.",
        "outdated": "Sem coleta desde {last}: os preços abaixo podem estar desatualizados.",
        "col_price": "Preço",
        "col_base_price": "Preço cheio",
        "col_discount": "Desconto",
        "price_drops": "Quedas de preço",
        "no_drops": "Nenhum preço caiu na última coleta.",
        "col_game": "Jogo",
        "col_store": "Loja",
        "col_before": "Antes",
        "col_now": "Agora",
        "col_drop": "Queda",
        "col_lowest_ever": "Menor já visto",
        "col_link": "Link",
        "open": "abrir",
        "yes": "sim",
        "cheapest": "Onde está mais barato",
        "col_cheapest_at": "Mais barato em",
        "col_difference": "Diferença",
        "col_historical_low": "Mínimo histórico",
        "col_threshold": "Seu limite",
        "col_below_threshold": "Abaixo do limite",
        "history": "Histórico",
        "game": "Jogo",
        "day": "Dia",
        "price": "Preço",
        "price_axis": "Preço (R$)",
        "discount": "Desconto %",
        "your_threshold": "seu limite {value}",
        "loading": "Carregando preços...",
        "alert_price": "**{price}** na {store}",
        "alert_was": "de {price} (-{pct}%)",
        "alert_many": "{n} jogo(s) abaixo do limite",
        "alert_bot": "Monitor de preços",
        "alert_test": "Teste do monitor de preços: o alerta está funcionando.",
        "issues_title": "Problemas na coleta",
        "issue_store_failed": "{store} falhou: {detail}",
        "issue_zero_price": "{game} veio com preço {now} na {store}",
        "issue_big_drop": "{game} caiu mais de 90% na {store}: {before} → {now}",
        "issue_missing": "{game} sumiu da {store}",
    },
}

DATE_FORMATS = {"en": "%b %d, %Y", "pt": "%d/%m/%Y"}
AXIS_DATE_FORMATS = {"en": "%b %d", "pt": "%d/%m"}


def t(lang: str, key: str, **values: object) -> str:
    return TEXTS[lang][key].format(**values)


def brl(value: float | None, lang: str) -> str:
    """Amounts are always in reais; only the separators follow the language."""
    if value is None or value != value:  # None or NaN
        return "—"
    text = f"R$ {value:,.2f}"
    if lang == "pt":
        text = text.replace(",", "X").replace(".", ",").replace("X", ".")
    return text


def brl_cents(cents: int, lang: str) -> str:
    return brl(cents / 100, lang)


def format_date(value: date | datetime, lang: str) -> str:
    return value.strftime(DATE_FORMATS[lang])
