from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ARQUIVO_JOGOS = RAIZ / "jogos.toml"
BANCO_PADRAO = RAIZ / "dados" / "precos.db"
BANCO_EXEMPLO = RAIZ / "dados" / "exemplo.db"


@dataclass(frozen=True)
class Jogo:
    nome: str
    steam_appid: int | None
    gog_slug: str | None
    limite_centavos: int | None


def para_centavos(valor: float | int | str) -> int:
    return round(float(valor) * 100)


def carregar_jogos(caminho: Path = ARQUIVO_JOGOS) -> list[Jogo]:
    with open(caminho, "rb") as f:
        dados = tomllib.load(f)
    jogos = []
    for item in dados.get("jogo", []):
        limite = item.get("limite")
        jogos.append(
            Jogo(
                nome=item["nome"],
                steam_appid=item.get("steam_appid"),
                gog_slug=item.get("gog_slug"),
                limite_centavos=para_centavos(limite) if limite is not None else None,
            )
        )
    nomes = [j.nome for j in jogos]
    repetidos = {n for n in nomes if nomes.count(n) > 1}
    if repetidos:
        raise ValueError(f"Nomes repetidos em {caminho.name}: {', '.join(sorted(repetidos))}")
    return jogos


def carregar_env(caminho: Path = RAIZ / ".env") -> None:
    """Variáveis já definidas no ambiente têm prioridade sobre o .env."""
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


def caminho_banco() -> Path:
    return Path(os.environ.get("MONITOR_DB", BANCO_PADRAO))
