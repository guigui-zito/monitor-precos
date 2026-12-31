"""Streamlit dashboard. Run with: uv run streamlit run src/price_monitor/dashboard.py"""

from __future__ import annotations

import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from price_monitor import analysis, db
from price_monitor.config import LANGUAGES, SAMPLE_DB, database_target, load_env, load_games, today
from price_monitor.i18n import AXIS_DATE_FORMATS, DATE_FORMATS, brl, format_date, t

st.set_page_config(page_title="Game price monitor", page_icon="🎮", layout="wide")

COLORS = alt.Scale(domain=["Steam", "GOG"], range=["#1f6feb", "#a23cc9"])
DASHES = alt.Scale(domain=["Steam", "GOG"], range=[[1, 0], [6, 6]])
OUTDATED_AFTER_DAYS = 2  # GitHub may start a scheduled run late or drop it
LANGUAGE_LABELS = {"en": "English", "pt": "Português"}


def streamlit_cloud_secrets() -> None:
    try:
        url = st.secrets.get("DATABASE_URL")
    except Exception:  # without secrets.toml Streamlit raises instead of returning nothing
        return
    if url:
        os.environ.setdefault("DATABASE_URL", url)


@st.cache_data(ttl=600, show_spinner=False)
def read(target: str) -> tuple[pd.DataFrame, bool]:
    # create_tables=False: in the cloud the dashboard connects with a read-only role.
    engine = db.connect(target, create_tables=False)
    try:
        return analysis.load_prices(engine), db.is_sample(engine)
    finally:
        engine.dispose()


load_env()
streamlit_cloud_secrets()
real = database_target()

with st.sidebar:
    requested = st.query_params.get("lang", "en")
    lang = st.radio(
        "Language / Idioma",
        LANGUAGES,
        index=LANGUAGES.index(requested) if requested in LANGUAGES else 0,
        format_func=LANGUAGE_LABELS.get,
        horizontal=True,
    )
    st.query_params["lang"] = lang

sources = {}
if "://" in real or Path(real).exists():
    sources["real"] = real
if SAMPLE_DB.exists():
    sources["sample"] = SAMPLE_DB
if not sources:
    st.title(t(lang, "title"))
    st.info(t(lang, "no_data"))
    st.stop()

with st.sidebar:
    st.header(t(lang, "source"))
    keys = list(sources)
    initial = keys.index("sample") if st.query_params.get("source") == "sample" and "sample" in keys else 0
    source = st.radio(
        t(lang, "source"),
        keys,
        index=initial,
        format_func=lambda k: t(lang, f"source_{k}"),
        label_visibility="collapsed",
    )
    st.query_params["source"] = source
    if "real" not in sources:
        st.caption(t(lang, "no_real_db"))


def money(value: float | None) -> str:
    return brl(value, lang)


def price_table(data: pd.DataFrame, price_columns: list[str], column_config: dict) -> None:
    # A Styler only changes the displayed text, so the columns still sort as numbers.
    st.dataframe(
        data.style.format(money, subset=price_columns),
        column_config=column_config,
        hide_index=True,
        width="stretch",
        placeholder=brl(None, lang),
    )


with st.spinner(t(lang, "loading")):
    df, is_sample = read(str(sources[source]))
games = load_games()

st.title(t(lang, "title"))
if is_sample:
    st.warning(t(lang, "sample_warning"), icon="⚠️")
if df.empty:
    st.info(t(lang, "empty_db"))
    st.stop()

last_day = df["day"].max()
days = df["day"].nunique()
st.caption(t(lang, "caption", days=days, last=format_date(last_day, lang)))
if not is_sample and days < 7 and SAMPLE_DB.exists():
    st.info(t(lang, "short_history", first=format_date(df["day"].min(), lang)))

if not is_sample and (today() - last_day.date()).days > OUTDATED_AFTER_DAYS:
    st.warning(t(lang, "outdated", last=format_date(last_day, lang)), icon="⚠️")

deals = analysis.current_deals(df, games)
st.subheader(t(lang, "deals"))
if deals.empty:
    st.write(t(lang, "no_deals"))
else:
    price_table(
        deals[["game", "store", "price", "base_price", "discount_pct", "threshold", "url"]],
        ["price", "base_price", "threshold"],
        {
            "game": t(lang, "col_game"),
            "store": t(lang, "col_store"),
            "price": t(lang, "col_price"),
            "base_price": t(lang, "col_base_price"),
            "discount_pct": st.column_config.NumberColumn(t(lang, "col_discount"), format="%d%%"),
            "threshold": t(lang, "col_threshold"),
            "url": st.column_config.LinkColumn(t(lang, "col_link"), display_text=t(lang, "open")),
        },
    )

comparison = analysis.compare_stores(df, games)
drops = analysis.price_drops(df)
drops_today = drops[drops["day"] == last_day]

c1, c2, c3, c4 = st.columns(4)
c1.metric(t(lang, "games_tracked"), comparison["game"].nunique())
c2.metric(t(lang, "drops_last_run"), len(drops_today))
c3.metric(t(lang, "below_threshold"), int(comparison["below_threshold"].sum()))
current = analysis.current_prices(df)
top = current.loc[current["discount_pct"].idxmax()]
c4.metric(t(lang, "biggest_discount"), f"{int(top['discount_pct'])}%", f"{top['game']} ({top['store']})", delta_color="off")

st.subheader(t(lang, "price_drops"))
if drops_today.empty:
    st.write(t(lang, "no_drops"))
else:
    price_table(
        drops_today.assign(lowest_ever=drops_today["lowest_ever"].map({True: t(lang, "yes"), False: ""}))[
            ["game", "store", "before", "now", "drop_pct", "lowest_ever", "url"]
        ],
        ["before", "now"],
        {
            "game": t(lang, "col_game"),
            "store": t(lang, "col_store"),
            "before": t(lang, "col_before"),
            "now": t(lang, "col_now"),
            "drop_pct": st.column_config.NumberColumn(t(lang, "col_drop"), format="%.1f%%"),
            "lowest_ever": t(lang, "col_lowest_ever"),
            "url": st.column_config.LinkColumn(t(lang, "col_link"), display_text=t(lang, "open")),
        },
    )

st.subheader(t(lang, "cheapest"))
stores = [s for s in ("Steam", "GOG") if s in comparison.columns]
view = comparison[["game", *stores, "cheapest_store", "difference", "historical_low", "threshold", "below_threshold"]].copy()
view["below_threshold"] = view["below_threshold"].map({True: "✅", False: ""})
price_table(
    view,
    [*stores, "difference", "historical_low", "threshold"],
    {
        "game": t(lang, "col_game"),
        "cheapest_store": t(lang, "col_cheapest_at"),
        "difference": t(lang, "col_difference"),
        "historical_low": t(lang, "col_historical_low"),
        "threshold": t(lang, "col_threshold"),
        "below_threshold": t(lang, "col_below_threshold"),
    },
)

st.subheader(t(lang, "history"))
# Fixed key: the label changes with the language, and without a key the chosen game would reset.
chosen = st.selectbox(t(lang, "game"), sorted(df["game"].unique()), key="chart_game")
# Lines are drawn in row order. Dashed GOG goes over solid Steam, so equal prices show both colors.
series = df[df["game"] == chosen].sort_values(["store", "day"], ascending=[False, True])
line = (
    alt.Chart(series)
    .mark_line(interpolate="step-after", strokeWidth=2.5)
    .encode(
        x=alt.X("day:T", title=None, axis=alt.Axis(format=AXIS_DATE_FORMATS[lang])),
        y=alt.Y("price:Q", title=t(lang, "price_axis"), scale=alt.Scale(zero=False)),
        color=alt.Color("store:N", scale=COLORS, title=t(lang, "col_store")),
        strokeDash=alt.StrokeDash("store:N", scale=DASHES, title=t(lang, "col_store")),
        tooltip=[
            alt.Tooltip("day:T", title=t(lang, "day"), format=DATE_FORMATS[lang]),
            alt.Tooltip("store:N", title=t(lang, "col_store")),
            alt.Tooltip("price:Q", title=t(lang, "price"), format=",.2f"),
            alt.Tooltip("discount_pct:Q", title=t(lang, "discount")),
        ],
    )
)
layers = [line]
threshold = next((g.threshold_cents for g in games if g.name == chosen), None)
if threshold is not None:
    value = threshold / 100
    rule = alt.Chart(pd.DataFrame({"threshold": [value]})).mark_rule(strokeDash=[6, 4], color="#d1242f").encode(y="threshold:Q")
    label = (
        alt.Chart(pd.DataFrame({"threshold": [value], "label": [t(lang, "your_threshold", value=money(value))]}))
        .mark_text(align="left", dx=4, dy=-6, color="#d1242f")
        .encode(y="threshold:Q", x=alt.value(0), text="label:N")
    )
    layers += [rule, label]
st.altair_chart(alt.layer(*layers).properties(height=340), width="stretch")
