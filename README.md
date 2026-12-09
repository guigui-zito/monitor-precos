# Monitor de preços de jogos

Coleta todo dia os preços de uma lista de jogos de PC na **Steam** e na **GOG**, guarda o histórico num banco **PostgreSQL**, mostra tudo num **dashboard em Streamlit** e avisa no **Discord** quando um jogo fica abaixo do preço que você definiu. Tudo roda na nuvem, sem depender de um computador ligado.

**Painel ao vivo:** https://monitor-precos-jogos.streamlit.app

![Dashboard com dados de exemplo](docs/dashboard.jpg)

> O print acima usa **dados de exemplo**: os preços de partida vêm de uma coleta real, mas o histórico de 90 dias e as promoções são simulados, só para demonstrar o painel. O próprio dashboard avisa quando está mostrando dados simulados.

## Como funciona

```
GitHub Actions (todo dia, 10h)            Neon (PostgreSQL)            Streamlit Community Cloud
  uv run coletar  ──── grava preços ───▶   precos, alertas   ◀── lê ───  painel público
        │                                                              (usuário só leitura)
        └──── preço ≤ limite ───▶ webhook do Discord
```

- **Coleta** os preços em reais pelos endpoints JSON públicos das lojas, sem raspar HTML. Os robots.txt das duas lojas não bloqueiam esses endereços. São poucas chamadas por dia: uma para todos os jogos da Steam e uma por jogo na GOG.
- **Guarda** um preço por jogo, loja e dia. Rodar a coleta de novo no mesmo dia atualiza o registro em vez de duplicar.
- **Mostra** no dashboard:
  - indicadores: jogos monitorados, quedas na última coleta, quantos estão abaixo do limite e o maior desconto do momento;
  - quedas de preço em relação à coleta anterior, marcando quando é o menor preço já visto;
  - comparação entre as lojas: onde está mais barato, a diferença, o mínimo histórico e o seu limite;
  - gráfico do histórico de cada jogo, com o limite desenhado.
- **Avisa no Discord** quando o preço fica abaixo ou igual ao limite. O aviso não se repete todo dia. Ele volta a sair quando o preço cai mais ou quando sai e volta para baixo do limite.

  <img src="docs/alerta-discord-steam.png" alt="Alerta no Discord: Cyberpunk 2077 na Steam" width="400"> <img src="docs/alerta-discord-gog.png" alt="Alerta no Discord: The Witcher 3 na GOG" width="400">
- **Continua funcionando** se uma loja sair do ar: ela aparece como aviso e a outra é coletada normalmente. Se nenhuma loja responder, a execução falha e o GitHub avisa por e-mail.

### Segurança

- A URL do banco e o webhook ficam nos **Secrets** do GitHub e do Streamlit. Nunca aparecem no código nem nos logs: a saída da coleta mostra só o servidor, sem usuário e senha.
- O painel público usa um **usuário só de leitura** no banco ([docs/painel-somente-leitura.sql](docs/painel-somente-leitura.sql)).
- As GitHub Actions usadas estão fixadas por hash de commit, não por tag.

## Tecnologias

Python 3.11+, httpx, PostgreSQL (Neon) e SQLite, SQLAlchemy, pandas, Streamlit, Altair, pytest, uv, GitHub Actions.

## Publicando na nuvem

1. **Neon:** crie um projeto em [neon.com](https://neon.com) e copie a *connection string*.
2. **GitHub:** em **Settings → Secrets and variables → Actions**, crie os secrets `DATABASE_URL` (a connection string) e `DISCORD_WEBHOOK_URL`.
3. Em **Actions → Coleta diária → Run workflow**, rode a primeira coleta. Ela cria as tabelas. Depois disso, a coleta roda sozinha todo dia às 10h (horário de Brasília).
4. No **SQL Editor** do Neon, rode [docs/painel-somente-leitura.sql](docs/painel-somente-leitura.sql) com uma senha forte.
5. **Streamlit Community Cloud:** em [share.streamlit.io](https://share.streamlit.io), crie um app apontando para este repositório, com o arquivo `src/monitor_precos/dashboard.py`. Em **Advanced settings → Secrets**, coloque a connection string do usuário `painel`:

   ```toml
   DATABASE_URL = "postgresql://painel:SENHA@ep-....neon.tech/neondb?sslmode=require"
   ```

O workflow [Testes](.github/workflows/testes.yml) roda a suíte a cada push, inclusive contra um PostgreSQL de verdade.

## Rodando localmente (Windows)

1. Instale o [uv](https://docs.astral.sh/uv/) e rode `instalar.bat`.
2. No Discord, abra as configurações do canal → **Integrações** → **Webhooks** → **Novo webhook** → **Copiar URL**. Cole a URL em `DISCORD_WEBHOOK_URL`, no arquivo `.env`.
3. Rode `coletar.bat --testar-alerta` para conferir se a mensagem chega no canal.
4. Rode `coletar.bat` para coletar e `dashboard.bat` para abrir o painel.

Sem `DATABASE_URL` no `.env`, os dados ficam em SQLite, em `dados/precos.db`. Para coletar todo dia sem a nuvem, `agendar.bat` cria uma tarefa diária às 10h no Agendador de Tarefas do Windows.

`gerar-exemplo.bat` recria `exemplo/exemplo.db`, o banco de dados simulados que vai junto com o repositório.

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
  banco.py      PostgreSQL ou SQLite (preços, alertas já enviados)
  alerta.py     regra do alerta e envio ao Discord
  coleta.py     comando "coletar"
  analise.py    tabelas do dashboard (pandas)
  dashboard.py  Streamlit
  exemplo.py    gera o banco de dados simulados
tests/          pytest; as lojas e o Discord são simulados, sem acesso à internet
.github/workflows/
  coleta.yml    coleta diária
  testes.yml    testes a cada push, com PostgreSQL
```

`requirements.txt` é gerado a partir do `uv.lock` (`uv export --no-dev --no-hashes`) para o Streamlit Cloud.

## Testes

```
uv run pytest
```

Os testes cobrem a leitura das respostas das duas lojas, o caso em que uma loja fica fora do ar, a gravação sem duplicar, a regra do alerta (dispara, não repete, volta a disparar), a mensagem enviada ao Discord, as tabelas do dashboard e a ocultação da senha nos logs. Com `TEST_DATABASE_URL` definido, o fluxo também roda num PostgreSQL de verdade, num schema temporário que é apagado no fim.

---

## English summary

**Game price monitor.** A scheduled GitHub Actions job collects PC game prices (in BRL) from Steam and GOG every day through their public JSON endpoints, stores one price per game, store and day in PostgreSQL (Neon), and sends a Discord webhook alert when a game drops below a user-defined threshold. Alerts don't repeat: they fire again only if the price drops further or crosses the threshold again. A public Streamlit dashboard, connected through a read-only database role, shows price drops since the last run, a cross-store comparison with historical lows, and a per-game price history chart. Secrets live in GitHub and Streamlit, never in code or logs. The pytest suite mocks the stores and Discord and also runs against a real PostgreSQL service in CI. SQLite is supported for local use.

**Stack:** Python, httpx, PostgreSQL, SQLAlchemy, pandas, Streamlit, Altair, pytest, uv, GitHub Actions.
