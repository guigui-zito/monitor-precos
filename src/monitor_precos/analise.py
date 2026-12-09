from __future__ import annotations

import pandas as pd
from sqlalchemy.engine import Engine

from .config import Jogo


def carregar(con: Engine) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT jogo, loja, dia, preco_centavos, preco_base_centavos, desconto_pct, url FROM precos",
        con,
    )
    df["dia"] = pd.to_datetime(df["dia"])
    df["preco"] = df["preco_centavos"] / 100
    df["preco_base"] = df["preco_base_centavos"] / 100
    return df.drop(columns=["preco_centavos", "preco_base_centavos"]).sort_values(["jogo", "loja", "dia"])


def atuais(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby(["jogo", "loja"], as_index=False).last()


def comparacao(df: pd.DataFrame, jogos: list[Jogo]) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    agora = atuais(df)
    tabela = agora.pivot(index="jogo", columns="loja", values="preco")
    lojas = list(tabela.columns)
    tabela["melhor_loja"] = tabela[lojas].idxmin(axis=1)
    tabela["melhor_preco"] = tabela[lojas].min(axis=1)
    tabela["economia"] = (tabela[lojas].max(axis=1) - tabela["melhor_preco"]).where(tabela[lojas].count(axis=1) > 1)
    tabela["minimo_historico"] = df.groupby("jogo")["preco"].min()
    limites = {j.nome: (j.limite_centavos / 100 if j.limite_centavos is not None else None) for j in jogos}
    tabela["limite"] = tabela.index.map(limites)
    tabela["abaixo_do_limite"] = tabela["melhor_preco"] <= tabela["limite"]
    return tabela.reset_index().sort_values("jogo")


def quedas(df: pd.DataFrame) -> pd.DataFrame:
    """Queda = último preço menor que o registro anterior da mesma loja."""
    linhas = []
    for (jogo, loja), grupo in df.groupby(["jogo", "loja"]):
        if len(grupo) < 2:
            continue
        anterior, atual = grupo.iloc[-2], grupo.iloc[-1]
        if atual["preco"] < anterior["preco"]:
            linhas.append(
                {
                    "jogo": jogo,
                    "loja": loja,
                    "dia": atual["dia"],
                    "antes": anterior["preco"],
                    "agora": atual["preco"],
                    "queda_pct": round((1 - atual["preco"] / anterior["preco"]) * 100, 1),
                    "menor_ja_visto": atual["preco"] <= grupo["preco"].min(),
                    "url": atual["url"],
                }
            )
    colunas = ["jogo", "loja", "dia", "antes", "agora", "queda_pct", "menor_ja_visto", "url"]
    return pd.DataFrame(linhas, columns=colunas).sort_values("queda_pct", ascending=False, ignore_index=True)
