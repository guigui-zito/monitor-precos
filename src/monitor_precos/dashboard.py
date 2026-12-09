"""Dashboard em Streamlit. Rode com: uv run streamlit run src/monitor_precos/dashboard.py"""

from __future__ import annotations

import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from monitor_precos import analise, banco
from monitor_precos.config import BANCO_EXEMPLO, carregar_env, carregar_jogos, destino_banco

st.set_page_config(page_title="Monitor de preços de jogos", page_icon="🎮", layout="wide")

CORES = alt.Scale(domain=["Steam", "GOG"], range=["#1f6feb", "#a23cc9"])


def brl(v: float | None) -> str:
    if v is None or pd.isna(v):
        return "—"
    return ("R$ {:,.2f}".format(v)).replace(",", "X").replace(".", ",").replace("X", ".")


def segredos_do_streamlit_cloud() -> None:
    try:
        url = st.secrets.get("DATABASE_URL")
    except Exception:  # sem secrets.toml o Streamlit levanta erro em vez de devolver vazio
        return
    if url:
        os.environ.setdefault("DATABASE_URL", url)


@st.cache_data(ttl=600, show_spinner="Carregando preços...")
def ler(destino: str) -> tuple[pd.DataFrame, bool]:
    # criar_tabelas=False: na nuvem o painel usa um usuário só de leitura.
    con = banco.conectar(destino, criar_tabelas=False)
    try:
        return analise.carregar(con), banco.eh_exemplo(con)
    finally:
        con.dispose()


carregar_env()
segredos_do_streamlit_cloud()
real = destino_banco()

opcoes = {}
if "://" in real or Path(real).exists():
    opcoes["Coleta real"] = real
if BANCO_EXEMPLO.exists():
    opcoes["Dados de exemplo (simulados)"] = BANCO_EXEMPLO
if not opcoes:
    st.title("Monitor de preços de jogos")
    st.info("Ainda não há dados. Rode `coletar.bat` (ou `gerar-exemplo.bat` para dados simulados).")
    st.stop()

with st.sidebar:
    st.header("Fonte")
    nomes = list(opcoes)
    inicial = 1 if st.query_params.get("fonte") == "exemplo" and len(nomes) > 1 else 0
    fonte = st.radio("Banco de dados", nomes, index=inicial, label_visibility="collapsed")
    if "Coleta real" not in opcoes:
        st.caption("Coleta real indisponível: DATABASE_URL não está definido nos Secrets do app.")

df, exemplo = ler(str(opcoes[fonte]))
jogos = carregar_jogos()

st.title("Monitor de preços de jogos")
if exemplo:
    st.warning(
        "**DADOS DE EXEMPLO.** O histórico abaixo é simulado para demonstrar o painel; "
        "os preços de partida vêm da coleta real, as promoções são inventadas.",
        icon="⚠️",
    )
if df.empty:
    st.info("O banco está vazio.")
    st.stop()

ultimo_dia = df["dia"].max()
dias = df["dia"].nunique()
st.caption(f"Steam e GOG, preços em reais · {dias} dia(s) de histórico · última coleta em {ultimo_dia:%d/%m/%Y}")
if not exemplo and dias < 7 and BANCO_EXEMPLO.exists():
    st.info(f"A coleta real começou em {df['dia'].min():%d/%m/%Y}. Para ver o painel com um histórico longo, escolha os dados de exemplo na barra lateral.")

comp = analise.comparacao(df, jogos)
qued = analise.quedas(df)
qued_hoje = qued[qued["dia"] == ultimo_dia]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Jogos monitorados", comp["jogo"].nunique())
c2.metric("Quedas na última coleta", len(qued_hoje))
c3.metric("Abaixo do seu limite", int(comp["abaixo_do_limite"].sum()))
atuais = analise.atuais(df)
maior = atuais.loc[atuais["desconto_pct"].idxmax()]
c4.metric("Maior desconto agora", f"{int(maior['desconto_pct'])}%", f"{maior['jogo']} ({maior['loja']})", delta_color="off")

st.subheader("Quedas de preço")
if qued_hoje.empty:
    st.write("Nenhum preço caiu na última coleta.")
else:
    st.dataframe(
        qued_hoje.assign(
            antes=qued_hoje["antes"].map(brl),
            agora=qued_hoje["agora"].map(brl),
            menor_ja_visto=qued_hoje["menor_ja_visto"].map({True: "sim", False: ""}),
        )[["jogo", "loja", "antes", "agora", "queda_pct", "menor_ja_visto", "url"]],
        column_config={
            "jogo": "Jogo",
            "loja": "Loja",
            "antes": "Antes",
            "agora": "Agora",
            "queda_pct": st.column_config.NumberColumn("Queda", format="%.1f%%"),
            "menor_ja_visto": "Menor já visto",
            "url": st.column_config.LinkColumn("Link", display_text="abrir"),
        },
        hide_index=True,
        use_container_width=True,
    )

st.subheader("Onde está mais barato")
lojas = [c for c in ("Steam", "GOG") if c in comp.columns]
vis = comp[["jogo", *lojas, "melhor_loja", "economia", "minimo_historico", "limite", "abaixo_do_limite"]].copy()
for col in [*lojas, "economia", "minimo_historico", "limite"]:
    vis[col] = vis[col].map(brl)
vis["abaixo_do_limite"] = vis["abaixo_do_limite"].map({True: "✅", False: ""})
st.dataframe(
    vis,
    column_config={
        "jogo": "Jogo",
        "melhor_loja": "Mais barato em",
        "economia": "Diferença",
        "minimo_historico": "Mínimo histórico",
        "limite": "Seu limite",
        "abaixo_do_limite": "Abaixo do limite",
    },
    hide_index=True,
    use_container_width=True,
)

st.subheader("Histórico")
escolhido = st.selectbox("Jogo", sorted(df["jogo"].unique()))
serie = df[df["jogo"] == escolhido]
linha = (
    alt.Chart(serie)
    .mark_line(interpolate="step-after", strokeWidth=2.5)
    .encode(
        x=alt.X("dia:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y("preco:Q", title="Preço (R$)", scale=alt.Scale(zero=False)),
        color=alt.Color("loja:N", scale=CORES, title="Loja"),
        tooltip=[
            alt.Tooltip("dia:T", title="Dia", format="%d/%m/%Y"),
            alt.Tooltip("loja:N", title="Loja"),
            alt.Tooltip("preco:Q", title="Preço", format=",.2f"),
            alt.Tooltip("desconto_pct:Q", title="Desconto %"),
        ],
    )
)
camadas = [linha]
limite = next((j.limite_centavos for j in jogos if j.nome == escolhido), None)
if limite is not None:
    regra = alt.Chart(pd.DataFrame({"limite": [limite / 100]})).mark_rule(strokeDash=[6, 4], color="#d1242f").encode(y="limite:Q")
    texto = alt.Chart(pd.DataFrame({"limite": [limite / 100], "rotulo": [f"seu limite {brl(limite / 100)}"]})).mark_text(
        align="left", dx=4, dy=-6, color="#d1242f"
    ).encode(y="limite:Q", x=alt.value(0), text="rotulo:N")
    camadas += [regra, texto]
st.altair_chart(alt.layer(*camadas).properties(height=340), use_container_width=True)
