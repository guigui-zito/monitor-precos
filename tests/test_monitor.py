import json
import os
import uuid
from datetime import date

import httpx
import pytest
import sqlalchemy as sa

from monitor_precos import analise, banco
from monitor_precos.alerta import deve_avisar, enviar_discord, montar_mensagem, reais, Aviso
from monitor_precos.coleta import coletar_tudo
from monitor_precos.config import Jogo, carregar_jogos, descrever_destino
from monitor_precos.lojas import Preco, capa_steam, coletar_gog, coletar_steam, novo_cliente

WITCHER = Jogo("The Witcher 3: Wild Hunt", 292030, "the_witcher_3_wild_hunt_game_of_the_year_edition", 3000)
GRATIS = Jogo("Jogo Gratuito", 570, None, None)

STEAM_RESP = {
    "292030": {
        "success": True,
        "data": {
            "price_overview": {
                "currency": "BRL",
                "initial": 12999,
                "final": 2599,
                "discount_percent": 80,
            }
        },
    },
    "570": {"success": True, "data": []},
}

GOG_RESP = {
    "products": [
        {"slug": "the_witcher_3_wild_hunt_complete_edition", "price": {}},
        {
            "slug": "the_witcher_3_wild_hunt_game_of_the_year_edition",
            "coverHorizontal": "https://images.gog-statics.com/witcher.png",
            "price": {
                "finalMoney": {"amount": "35.99", "currency": "BRL"},
                "baseMoney": {"amount": "159.99", "currency": "BRL"},
            },
        },
    ]
}


def transporte(rotas: dict[str, tuple[int, object]], chamadas: list | None = None):
    def handler(req: httpx.Request) -> httpx.Response:
        if chamadas is not None:
            chamadas.append(req)
        for trecho, (status, corpo) in rotas.items():
            if trecho in str(req.url):
                return httpx.Response(status, json=corpo)
        return httpx.Response(404, json={})

    return httpx.MockTransport(handler)




def test_steam_le_preco_e_ignora_gratuito():
    chamadas = []
    with novo_cliente(transporte({"steampowered": (200, STEAM_RESP)}, chamadas)) as c:
        precos, avisos = coletar_steam(c, [WITCHER, GRATIS])
    assert precos == [
        Preco(WITCHER.nome, "Steam", 2599, 12999, 80, "https://store.steampowered.com/app/292030/")
    ]
    assert avisos and "Jogo Gratuito" in avisos[0]
    # um único pedido para os dois jogos, com preços do Brasil
    assert len(chamadas) == 1
    assert chamadas[0].url.params["cc"] == "br"
    assert chamadas[0].url.params["appids"] == "292030,570"


def test_gog_escolhe_produto_pelo_slug():
    chamadas = []
    with novo_cliente(transporte({"catalog.gog": (200, GOG_RESP)}, chamadas)) as c:
        precos, avisos = coletar_gog(c, [WITCHER])
    assert avisos == []
    assert precos[0].preco_centavos == 3599
    assert precos[0].preco_base_centavos == 15999
    assert precos[0].desconto_pct == 78
    assert precos[0].capa == "https://images.gog-statics.com/witcher.png"
    assert chamadas[0].url.params["query"] == "like:The Witcher 3"


def test_loja_fora_do_ar_nao_derruba_as_outras():
    rotas = {"steampowered": (503, {}), "catalog.gog": (200, GOG_RESP)}
    with novo_cliente(transporte(rotas)) as c:
        precos, avisos = coletar_tudo(c, [WITCHER])
    assert [p.loja for p in precos] == ["GOG"]
    assert any("Steam: falhou" in a for a in avisos)


def test_jogos_toml_do_projeto_e_valido():
    jogos = carregar_jogos()
    assert len(jogos) >= 5
    assert all(j.steam_appid for j in jogos)




def preco(valor: int, loja: str = "Steam") -> Preco:
    return Preco(WITCHER.nome, loja, valor, 12999, 0, "u")


def test_salvar_no_mesmo_dia_atualiza_sem_duplicar():
    con = banco.conectar(":memory:")
    banco.salvar(con, [preco(5000)], date(2026, 12, 1))
    banco.salvar(con, [preco(4000)], date(2026, 12, 1))
    linhas = banco.historico(con, WITCHER.nome, "Steam")
    assert [(r["dia"], r["preco_centavos"]) for r in linhas] == [("2026-12-01", 4000)]




def test_alerta_dispara_uma_vez_e_rearma_quando_volta_a_subir():
    con = banco.conectar(":memory:")
    d1, d2, d3, d4, d5 = (date(2026, 12, d) for d in range(1, 6))

    assert not deve_avisar(con, WITCHER, preco(5000), d1)  # acima do limite

    assert deve_avisar(con, WITCHER, preco(2999), d2)  # cruzou o limite
    banco.salvar(con, [preco(2999)], d2)
    banco.registrar_alerta(con, WITCHER.nome, "Steam", d2, 2999)

    assert not deve_avisar(con, WITCHER, preco(2999), d3)  # mesmo preço: não repete
    banco.salvar(con, [preco(2999)], d3)
    assert deve_avisar(con, WITCHER, preco(2499), d3)  # caiu mais: avisa de novo

    banco.salvar(con, [preco(5000)], d4)  # promoção acabou
    assert deve_avisar(con, WITCHER, preco(2999), d5)  # voltou a cruzar o limite


def test_alerta_sem_limite_nunca_dispara():
    con = banco.conectar(":memory:")
    p = Preco(GRATIS.nome, "Steam", 0, 0, 0, "u")
    assert not deve_avisar(con, GRATIS, p, date(2026, 12, 1))


def test_mensagem_e_envio_para_o_discord():
    msg = montar_mensagem([Aviso(WITCHER, Preco(WITCHER.nome, "GOG", 2599, 15999, 84, "https://gog/x", "https://img/capa.jpg"))])
    embed = msg["embeds"][0]
    assert embed["title"] == WITCHER.nome
    assert embed["image"] == {"url": "https://img/capa.jpg"}
    assert "limite" not in embed["description"]
    assert "R$ 25,99" in embed["description"] and "-84%" in embed["description"]
    assert embed["url"] == "https://gog/x"

    recebidos = []

    def handler(req):
        recebidos.append(json.loads(req.content))
        return httpx.Response(204)

    enviar_discord("https://discord.test/webhook", msg, transport=httpx.MockTransport(handler))
    assert recebidos == [msg]

    with pytest.raises(RuntimeError):
        enviar_discord("https://discord.test/webhook", msg, transport=httpx.MockTransport(lambda r: httpx.Response(401)))


def test_formato_em_reais():
    assert reais(123456) == "R$ 1.234,56"
    assert reais(999) == "R$ 9,99"




def test_comparacao_e_quedas():
    con = banco.conectar(":memory:")
    banco.salvar(con, [preco(5000, "Steam"), preco(4500, "GOG")], date(2026, 12, 1))
    banco.salvar(con, [preco(2500, "Steam"), preco(4500, "GOG")], date(2026, 12, 2))
    df = analise.carregar(con)

    comp = analise.comparacao(df, [WITCHER]).iloc[0]
    assert comp["melhor_loja"] == "Steam"
    assert comp["melhor_preco"] == 25.0
    assert comp["economia"] == 20.0
    assert bool(comp["abaixo_do_limite"])

    q = analise.quedas(df)
    assert list(q["loja"]) == ["Steam"]
    assert q.iloc[0]["queda_pct"] == 50.0
    assert bool(q.iloc[0]["menor_ja_visto"])


def test_url_do_banco():
    assert banco.url_do_banco("postgresql://u:s@host/db?sslmode=require").startswith("postgresql+psycopg://")
    assert banco.url_do_banco(":memory:") == "sqlite://"


def test_logs_nao_mostram_senha_do_banco():
    assert descrever_destino("postgresql://usuario:segredo@ep-x.neon.tech/neondb?sslmode=require") == (
        "postgresql://ep-x.neon.tech/neondb"
    )


@pytest.fixture
def postgres():
    """Roda só com TEST_DATABASE_URL definido; usa um schema descartável para não tocar nos dados reais."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL não definido")
    schema = f"teste_{uuid.uuid4().hex[:8]}"
    admin = sa.create_engine(banco.url_do_banco(url))
    with admin.begin() as c:
        c.execute(sa.text(f"CREATE SCHEMA {schema}"))
    engine = sa.create_engine(banco.url_do_banco(url), connect_args={"options": f"-csearch_path={schema}"})
    with engine.begin() as c:
        for comando in banco.ESQUEMA:
            c.execute(sa.text(comando))
    yield engine
    engine.dispose()
    with admin.begin() as c:
        c.execute(sa.text(f"DROP SCHEMA {schema} CASCADE"))
    admin.dispose()


def test_fluxo_completo_no_postgres(postgres):
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    banco.salvar(postgres, [preco(5000)], d1)
    banco.salvar(postgres, [preco(5000)], d1)
    assert deve_avisar(postgres, WITCHER, preco(2999), d2)
    banco.salvar(postgres, [preco(2999)], d2)
    banco.registrar_alerta(postgres, WITCHER.nome, "Steam", d2, 2999)
    assert not deve_avisar(postgres, WITCHER, preco(2999), d2)
    assert len(banco.historico(postgres, WITCHER.nome, "Steam")) == 2
    assert len(analise.carregar(postgres)) == 2
    banco.marcar_exemplo(postgres)
    assert banco.eh_exemplo(postgres)


def test_capa_da_steam_usa_a_api_e_tem_reserva():
    resp = {"292030": {"success": True, "data": {"header_image": "https://cdn/hash/header.jpg"}}}
    with novo_cliente(transporte({"steampowered": (200, resp)})) as c:
        assert capa_steam(c, 292030) == "https://cdn/hash/header.jpg"
    with novo_cliente(transporte({"steampowered": (500, None)})) as c:
        assert capa_steam(c, 292030).endswith("/apps/292030/header.jpg")


def test_mensagem_sem_capa_nao_tem_imagem():
    msg = montar_mensagem([Aviso(WITCHER, preco(2599))])
    assert "image" not in msg["embeds"][0]
