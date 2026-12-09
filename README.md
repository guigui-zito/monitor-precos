# Monitor de preços de jogos

Coleta todo dia os preços de uma lista de jogos de PC na **Steam** e na **GOG**, guarda o histórico num banco SQLite, mostra tudo num **dashboard em Streamlit** e avisa no **Discord** quando um jogo fica abaixo do preço que você definiu.

![Dashboard com dados de exemplo](docs/dashboard.jpg)

> O print acima usa **dados de exemplo**: os preços de partida vêm de uma coleta real, mas o histórico de 90 dias e as promoções são simulados, só para demonstrar o painel. O próprio dashboard avisa quando está mostrando dados simulados.

## O que faz

- **Coleta** os preços em reais pelos endpoints JSON públicos das lojas, sem raspar HTML. Os robots.txt das duas lojas não bloqueiam esses endereços. São poucas chamadas por dia: uma para todos os jogos da Steam e uma por jogo na GOG.
- **Guarda** um preço por jogo, loja e dia. Rodar a coleta de novo no mesmo dia atualiza o registro em vez de duplicar.
- **Mostra** no dashboard:
  - indicadores: jogos monitorados, quedas na última coleta, quantos estão abaixo do limite e o maior desconto do momento;
  - quedas de preço em relação à coleta anterior, marcando quando é o menor preço já visto;
  - comparação entre as lojas: onde está mais barato, a diferença, o mínimo histórico e o seu limite;
  - gráfico do histórico de cada jogo, com o limite desenhado.
- **Avisa no Discord** quando o preço fica abaixo ou igual ao limite. O aviso não se repete todo dia. Ele volta a sair quando o preço cai mais ou quando sai e volta para baixo do limite.

  ![Mensagem de teste do alerta no Discord](docs/alerta-discord-teste.png)
- **Continua funcionando** se uma loja sair do ar: ela aparece como aviso e a outra é coletada normalmente.

## Tecnologias

Python 3.11+, httpx, SQLite, pandas, Streamlit, Altair, pytest, uv.

## Como usar (Windows)

1. Instale o [uv](https://docs.astral.sh/uv/) e rode `instalar.bat`.
2. No Discord, abra as configurações do canal → **Integrações** → **Webhooks** → **Novo webhook** → **Copiar URL**. Cole a URL em `DISCORD_WEBHOOK_URL`, no arquivo `.env`.
3. Rode `coletar.bat --testar-alerta` para conferir se a mensagem chega no canal.
4. Edite `jogos.toml` com os jogos e os limites de preço que você quer.
5. Rode `coletar.bat` uma vez. Para coletar todo dia automaticamente, rode `agendar.bat`, que cria uma tarefa diária às 10h no Agendador de Tarefas do Windows.
6. Abra o painel com `dashboard.bat`.

Para ver o painel antes de ter histórico, rode `gerar-exemplo.bat`. Ele cria um banco separado, `dados/exemplo.db`, marcado como exemplo.

Em outros sistemas, os comandos são `uv run coletar`, `uv run gerar-exemplo` e `uv run streamlit run src/monitor_precos/dashboard.py`.

### Adicionando um jogo

```toml
[[jogo]]
nome = "Hollow Knight"
steam_appid = 367520            # store.steampowered.com/app/367520/
gog_slug = "hollow_knight"      # gog.com/pt/game/hollow_knight (opcional)
limite = 20.00                  # alerta quando o preço for menor ou igual a R$ 20,00
```

## Estrutura

```
src/monitor_precos/
  lojas.py      coleta na Steam e na GOG
  banco.py      SQLite (preços, alertas já enviados)
  alerta.py     regra do alerta e envio ao Discord
  coleta.py     comando "coletar"
  analise.py    tabelas do dashboard (pandas)
  dashboard.py  Streamlit
  exemplo.py    gera o banco de dados simulados
tests/          pytest, sem acesso à internet (respostas das lojas simuladas)
```

## Testes

```
uv run pytest
```

Os testes cobrem a leitura das respostas das duas lojas, o caso em que uma loja fica fora do ar, a gravação sem duplicar, a regra do alerta (dispara, não repete, volta a disparar), a mensagem enviada ao Discord e as tabelas do dashboard.

---

## English summary

**Game price monitor.** A daily job collects PC game prices (in BRL) from Steam and GOG through their public JSON endpoints, stores one price per game, store and day in SQLite, and sends a Discord webhook alert when a game drops below a user-defined threshold. Alerts don't repeat: they fire again only if the price drops further or crosses the threshold again. A Streamlit dashboard shows price drops since the last run, a cross-store comparison with historical lows, and a per-game price history chart. If one store fails, the other is still collected. Includes a pytest suite with mocked HTTP, Windows scripts for setup and scheduling, and a clearly labeled simulated dataset for demos.

**Stack:** Python, httpx, SQLite, pandas, Streamlit, Altair, pytest, uv.
