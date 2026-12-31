[English](README.md) · **Português**

# Monitor de preços de jogos

[![Tests](https://github.com/guigui-zito/monitor-precos/actions/workflows/tests.yml/badge.svg)](https://github.com/guigui-zito/monitor-precos/actions/workflows/tests.yml) [![Daily collection](https://github.com/guigui-zito/monitor-precos/actions/workflows/collect.yml/badge.svg)](https://github.com/guigui-zito/monitor-precos/actions/workflows/collect.yml) [![License: MIT](https://img.shields.io/github/license/guigui-zito/monitor-precos)](LICENSE)

Coleta todo dia os preços de uma lista de jogos de PC na **Steam** e na **GOG**, guarda o histórico num banco **PostgreSQL**, mostra tudo num **dashboard em Streamlit** (em inglês e português) e avisa no **Discord** quando um jogo fica abaixo do preço que você definiu. Tudo roda na nuvem, sem depender de um computador ligado.

**Painel ao vivo:** https://monitor-precos-jogos.streamlit.app

![Painel com dados de exemplo, trocando de inglês para português](docs/dashboard.gif)

> A gravação usa **dados de exemplo**: os preços de partida vêm de uma coleta real, mas o histórico de 90 dias e as promoções são simulados, só para demonstrar o painel. O próprio dashboard avisa quando está mostrando dados simulados.

## Problema → solução → resultado

**Problema.** Os preços de jogos na Steam e na GOG mudam o tempo todo, as promoções duram poucos dias e o mesmo jogo pode custar valores bem diferentes em cada loja. Conferir as páginas das lojas à mão todo dia não dá conta, e é fácil perder uma promoção.

**Solução.** Uma tarefa agendada coleta os preços das duas lojas todo dia, guarda o histórico no PostgreSQL, compara as lojas num painel público e avisa no Discord só quando um jogo chega ao preço que você definiu, ou quando a própria coleta parece errada.

**Resultado.**
- Sem intervenção: roda todo dia no GitHub Actions e fica no ar nos planos gratuitos (GitHub, Neon, Streamlit Community Cloud), sem computador ligado.
- Uma mensagem no Discord quando aparece uma oferta, e não um relatório diário para ler. Na primeira coleta real, ele apontou o Cyberpunk 2077 a R$ 59,97 na Steam, R$ 139,93 a menos que na GOG.
- Problemas aparecem sozinhos: uma loja que falha ou um preço suspeito chega no Discord uma vez, em vez de sumir do histórico sem ninguém perceber.
- 62 testes automáticos, incluindo o próprio painel nos dois idiomas e o fluxo do banco e a migração num PostgreSQL de verdade no CI.

## Como funciona

```
GitHub Actions (todo dia, 10h07)          Neon (PostgreSQL)            Streamlit Community Cloud
  uv run collect  ──── grava preços ───▶   prices, alerts    ◀── lê ───  painel público
        │                                                              (usuário só leitura)
        ├──── preço ≤ limite ───▶ webhook do Discord
        └── problema na coleta ─▶ webhook do Discord

GitHub Actions (a cada 6 horas) ── visita com navegador ──▶ painel não hiberna
```

- **Coleta** os preços em reais pelos endpoints JSON públicos das lojas, sem raspar HTML. Os robots.txt das duas lojas não bloqueiam esses endereços. São poucas chamadas por dia: uma para todos os jogos da Steam e uma por jogo na GOG.
- **Guarda** um preço por jogo, loja e dia, com a data no horário de São Paulo. Rodar a coleta de novo no mesmo dia atualiza o registro em vez de duplicar.
- **Mostra** no dashboard:
  - ofertas do momento no topo: todo preço da última coleta que está no seu limite ou abaixo dele, com link para a loja;
  - indicadores: jogos monitorados, quedas na última coleta, quantos estão abaixo do limite e o maior desconto do momento;
  - quedas de preço em relação à coleta anterior, marcando quando é o menor preço já visto;
  - comparação entre as lojas: onde está mais barato (as duas, quando empatam), a diferença, o mínimo histórico e o seu limite;
  - gráfico do histórico de cada jogo, com o limite desenhado.

  Só a última coleta conta como preço atual: um preço que a loja parou de devolver fica no histórico, mas não entra na comparação. Se a própria coleta parar por mais de dois dias, o painel avisa.
- **Avisa no Discord** quando o preço fica abaixo ou igual ao limite. O aviso não se repete todo dia. Ele volta a sair quando o preço cai mais ou quando sai e volta para baixo do limite. O Discord aceita 10 alertas por mensagem, então listas maiores saem em várias, e só o que o Discord aceitou é marcado como enviado; o resto é tentado de novo na próxima coleta. Os alertas saem em inglês por padrão, ou em português com `ALERT_LANGUAGE=pt`.

  <img src="docs/alerta-discord-steam.png" alt="Alerta no Discord: Cyberpunk 2077 na Steam" width="400"> <img src="docs/alerta-discord-gog.png" alt="Alerta no Discord: The Witcher 3 na GOG" width="400">
- **Continua funcionando** se uma loja sair do ar: a outra é coletada normalmente, e uma chamada que falha na GOG só afeta aquele jogo. Se nenhuma loja responder, a execução falha e o GitHub avisa por e-mail.
- **Avisa sobre problemas na coleta** no Discord: uma loja que falhou, um preço zerado, uma queda de mais de 90% em relação ao último preço guardado ou um jogo que não voltou de uma loja. Cada problema é avisado uma vez, e de novo só se ele sumir e voltar. Um preço zerado é avisado, mas nunca é gravado nem tratado como oferta.
- **Mantém o painel acordado.** O Streamlit Community Cloud põe os apps para dormir depois de 12 horas sem acesso, e uma requisição HTTP simples não conta. Um workflow abre o painel num navegador sem tela a cada 6 horas e clica no botão de acordar quando precisa.

### Segurança

- A URL do banco e o webhook ficam nos **Secrets** do GitHub e do Streamlit. Nunca aparecem no código nem nos logs: a saída da coleta mostra só o servidor, sem usuário e senha.
- O painel público usa um **usuário só de leitura** no banco ([docs/dashboard-readonly-role.sql](docs/dashboard-readonly-role.sql)).
- As GitHub Actions usadas estão fixadas por hash de commit, não por tag.

## Tecnologias

Python 3.11+, httpx, PostgreSQL (Neon) e SQLite, SQLAlchemy, pandas, Streamlit, Altair, pytest, ruff, uv, GitHub Actions.

## Publicando na nuvem

1. **Neon:** crie um projeto em [neon.com](https://neon.com) e copie a *connection string*.
2. **GitHub:** em **Settings → Secrets and variables → Actions**, crie os secrets `DATABASE_URL` (a connection string) e `DISCORD_WEBHOOK_URL`. Se quiser, crie também a variável `ALERT_LANGUAGE` (`en` ou `pt`); sem ela, o workflow usa `pt`.
3. Em **Actions → Daily collection → Run workflow**, rode a primeira coleta. Ela cria as tabelas. Depois disso, a coleta roda sozinha todo dia às 10h07 (horário de Brasília); o GitHub pode iniciar execuções agendadas com atraso.
4. No **SQL Editor** do Neon, rode [docs/dashboard-readonly-role.sql](docs/dashboard-readonly-role.sql) com uma senha forte.
5. **Streamlit Community Cloud:** em [share.streamlit.io](https://share.streamlit.io), crie um app apontando para este repositório, com o arquivo `src/price_monitor/dashboard.py`. Em **Advanced settings → Secrets**, coloque a connection string do usuário só de leitura:

   ```toml
   DATABASE_URL = "postgresql://dashboard_reader:SENHA@ep-....neon.tech/neondb?sslmode=require"
   ```

O painel abre em inglês; `?lang=pt` abre em português e `?source=sample` abre os dados de exemplo.

O workflow [Tests](.github/workflows/tests.yml) roda o ruff e os testes a cada push, inclusive contra um PostgreSQL de verdade.

## Rodando localmente (Windows)

1. Instale o [uv](https://docs.astral.sh/uv/) e rode `install.bat`.
2. No Discord, abra as configurações do canal → **Integrações** → **Webhooks** → **Novo webhook** → **Copiar URL**. Cole a URL em `DISCORD_WEBHOOK_URL`, no arquivo `.env`.
3. Rode `collect.bat --test-alert` para conferir se a mensagem chega no canal.
4. Rode `collect.bat` para coletar e `dashboard.bat` para abrir o painel.

Sem `DATABASE_URL` no `.env`, os dados ficam em SQLite, em `data/prices.db`. Para coletar todo dia sem a nuvem, `schedule.bat` cria uma tarefa diária às 10h no Agendador de Tarefas do Windows.

`generate-sample.bat` recria `sample/sample.db`, o banco de dados simulados que vai junto com o repositório.

Em outros sistemas, os comandos são `uv run collect`, `uv run generate-sample` e `uv run streamlit run src/price_monitor/dashboard.py`.

### Adicionando um jogo

```toml
[[game]]
name = "Hollow Knight"
steam_appid = 367520            # store.steampowered.com/app/367520/
gog_slug = "hollow_knight"      # gog.com/game/hollow_knight (opcional)
threshold = 20.00               # alerta quando o preço for menor ou igual a R$ 20,00
```

## Estrutura

```
src/price_monitor/
  stores.py     coleta na Steam e na GOG
  db.py         PostgreSQL ou SQLite (preços, alertas já enviados)
  alerts.py     regra do alerta e envio ao Discord
  collect.py    comando "collect"
  analysis.py   tabelas do dashboard (pandas)
  dashboard.py  Streamlit
  i18n.py       textos em inglês e português
  sample.py     gera o banco de dados simulados
  health.py     verificações de problemas na coleta
scripts/keep_awake.py   visita com navegador que mantém o painel acordado
src/monitor_precos/dashboard.py   ponto de entrada mantido para o app que já está no Streamlit Cloud
tests/          pytest; as lojas e o Discord são simulados, sem acesso à internet
.github/workflows/
  collect.yml   coleta diária
  tests.yml     ruff e testes a cada push, com PostgreSQL
  keep-awake.yml  visita ao painel a cada 6 horas
```

A primeira versão do projeto usava nomes de tabelas e colunas em português. O `db.connect` renomeia tudo na primeira execução (`migrate_legacy_schema`), mantendo o histórico e as permissões do usuário só de leitura.

`requirements.txt` é gerado a partir do `uv.lock` (`uv export --no-dev --no-hashes`) para o Streamlit Cloud.

## Testes

```
uv run pytest
uv run ruff check
```

Os testes cobrem a leitura das respostas das duas lojas, o caso em que uma loja fica fora do ar ou muda o formato, a gravação sem duplicar, a regra do alerta (dispara, não repete, volta a disparar), os lotes e as mensagens recusadas, os preços zerados, a mensagem enviada ao Discord nos dois idiomas, as verificações de problemas na coleta e a regra de não repetir o aviso, as tabelas do dashboard, o painel rodando sem navegador nos dois idiomas (`AppTest` do Streamlit), a migração do esquema antigo e a ocultação da senha nos logs. Com `TEST_DATABASE_URL` definido, o fluxo e a migração também rodam num PostgreSQL de verdade, num schema temporário que é apagado no fim.

