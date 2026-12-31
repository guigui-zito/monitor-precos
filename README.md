**English** · [Português](README.pt-BR.md)

# Game price monitor

[![Tests](https://github.com/guigui-zito/monitor-precos/actions/workflows/tests.yml/badge.svg)](https://github.com/guigui-zito/monitor-precos/actions/workflows/tests.yml) [![Daily collection](https://github.com/guigui-zito/monitor-precos/actions/workflows/collect.yml/badge.svg)](https://github.com/guigui-zito/monitor-precos/actions/workflows/collect.yml) [![License: MIT](https://img.shields.io/github/license/guigui-zito/monitor-precos)](LICENSE)

Collects the prices of a list of PC games on **Steam** and **GOG** every day, keeps the history in a **PostgreSQL** database, shows everything on a **Streamlit dashboard** (English and Portuguese) and sends a **Discord** alert when a game drops below the price you set. It all runs in the cloud, with no computer left on.

**Live dashboard:** https://monitor-precos-jogos.streamlit.app

![Dashboard with sample data, switching from English to Portuguese](docs/dashboard.gif)

> The recording uses **sample data**: starting prices come from a real collection, but the 90-day history and the sales are simulated to demonstrate the dashboard. The dashboard itself warns when it shows simulated data.

## Problem → solution → result

**Problem.** Game prices on Steam and GOG change all the time, sales last a few days, and the same game can cost very different amounts in each store. Checking store pages by hand every day doesn't scale, and a sale is easy to miss.

**Solution.** A scheduled job collects both stores' prices every day, keeps the history in PostgreSQL, compares the stores on a public dashboard and posts to Discord only when a game reaches the price you set, or when the collection itself looks wrong.

**Result.**
- Hands-off: it runs daily on GitHub Actions and stays online on free tiers (GitHub, Neon, Streamlit Community Cloud), with no computer left on.
- One Discord message when there's a deal, not a daily report to read. On the first real run it flagged Cyberpunk 2077 at R$ 59.97 on Steam, R$ 139.93 less than on GOG.
- Problems surface on their own: a store that fails or a suspicious price shows up in Discord once, instead of silently missing from the history.
- 62 automated tests, including the dashboard itself in both languages and the database flow and migration against a real PostgreSQL in CI.

## How it works

```
GitHub Actions (daily, 10:07 BRT)       Neon (PostgreSQL)             Streamlit Community Cloud
  uv run collect  ─── saves prices ──▶   prices, alerts   ◀── reads ──  public dashboard
        │                                                              (read-only role)
        ├──── price ≤ threshold ───▶ Discord webhook
        └──── collection issue  ───▶ Discord webhook

GitHub Actions (every 6 hours) ── headless browser visit ──▶ dashboard stays awake
```

- **Collects** prices in BRL from the stores' public JSON endpoints, with no HTML scraping. Neither store's robots.txt blocks these addresses. It's a handful of requests per day: one for all Steam games and one per game on GOG.
- **Stores** one price per game, store and day, dated in São Paulo time. Running the collection again on the same day updates the record instead of duplicating it.
- **Shows** on the dashboard:
  - current deals at the top: every price from the last run at or below your threshold, with a link to the store;
  - indicators: games tracked, drops in the last run, how many are below the threshold and the biggest current discount;
  - price drops since the previous run, flagging the lowest price ever seen;
  - store comparison: where it's cheapest (both stores when they tie), the difference, the historical low and your threshold;
  - a price history chart for each game, with the threshold drawn on it.

  Only the last run counts as current: a price a store stopped returning stays in the history but is not compared. If the collection itself stops for more than two days, the dashboard says so.
- **Alerts on Discord** when the price is at or below the threshold. The alert doesn't repeat every day: it fires again only when the price drops further or goes back above the threshold and crosses it again. Discord takes 10 alerts per message, so longer lists go out in several, and only what Discord accepted is marked as sent; the rest is tried again on the next run. Alerts are in English by default or Portuguese with `ALERT_LANGUAGE=pt`.

  <img src="docs/alerta-discord-steam.png" alt="Discord alert: Cyberpunk 2077 on Steam" width="400"> <img src="docs/alerta-discord-gog.png" alt="Discord alert: The Witcher 3 on GOG" width="400">
- **Keeps working** if a store is down: the other store is still collected, and one failed GOG request only costs that game. If no store answers, the run fails and GitHub sends an email.
- **Reports collection issues** on Discord: a store that failed, a price of zero, a drop of more than 90% from the last stored price, or a game that didn't come back from a store. Each issue is sent once, and again only if it clears and comes back. A price of zero is reported but never stored or treated as a deal.
- **Keeps the dashboard awake.** Streamlit Community Cloud puts apps to sleep after 12 hours without traffic, and a plain HTTP request doesn't count. A workflow opens the dashboard in a headless browser every 6 hours and clicks the wake-up button when needed.

### Security

- The database URL and the webhook live in GitHub and Streamlit **Secrets**. They never appear in code or logs: the collection output shows only the server, without user and password.
- The public dashboard uses a **read-only database role** ([docs/dashboard-readonly-role.sql](docs/dashboard-readonly-role.sql)).
- The GitHub Actions used are pinned by commit hash, not by tag.

## Stack

Python 3.11+, httpx, PostgreSQL (Neon) and SQLite, SQLAlchemy, pandas, Streamlit, Altair, pytest, ruff, uv, GitHub Actions.

## Deploying to the cloud

1. **Neon:** create a project at [neon.com](https://neon.com) and copy the *connection string*.
2. **GitHub:** under **Settings → Secrets and variables → Actions**, create the secrets `DATABASE_URL` (the connection string) and `DISCORD_WEBHOOK_URL`. Optionally, create the variable `ALERT_LANGUAGE` (`en` or `pt`); the workflow defaults to `pt`.
3. Under **Actions → Daily collection → Run workflow**, run the first collection. It creates the tables. After that it runs by itself every day at 10:07 (Brasília time); GitHub may start scheduled runs late.
4. In the Neon **SQL Editor**, run [docs/dashboard-readonly-role.sql](docs/dashboard-readonly-role.sql) with a strong password.
5. **Streamlit Community Cloud:** at [share.streamlit.io](https://share.streamlit.io), create an app pointing to this repository with the file `src/price_monitor/dashboard.py`. Under **Advanced settings → Secrets**, add the connection string of the read-only role:

   ```toml
   DATABASE_URL = "postgresql://dashboard_reader:PASSWORD@ep-....neon.tech/neondb?sslmode=require"
   ```

The dashboard opens in English; `?lang=pt` opens it in Portuguese and `?source=sample` opens the sample data.

The [Tests](.github/workflows/tests.yml) workflow runs ruff and the test suite on every push, including against a real PostgreSQL.

## Running locally (Windows)

1. Install [uv](https://docs.astral.sh/uv/) and run `install.bat`.
2. In Discord, open the channel settings → **Integrations** → **Webhooks** → **New Webhook** → **Copy Webhook URL**. Paste the URL into `DISCORD_WEBHOOK_URL` in the `.env` file.
3. Run `collect.bat --test-alert` to check that the message reaches the channel.
4. Run `collect.bat` to collect and `dashboard.bat` to open the dashboard.

Without `DATABASE_URL` in `.env`, data goes to SQLite at `data/prices.db`. To collect every day without the cloud, `schedule.bat` creates a daily 10:00 task in Windows Task Scheduler.

`generate-sample.bat` rebuilds `sample/sample.db`, the simulated database shipped with the repository.

On other systems the commands are `uv run collect`, `uv run generate-sample` and `uv run streamlit run src/price_monitor/dashboard.py`.

### Adding a game

```toml
[[game]]
name = "Hollow Knight"
steam_appid = 367520            # store.steampowered.com/app/367520/
gog_slug = "hollow_knight"      # gog.com/game/hollow_knight (optional)
threshold = 20.00               # alert when the price is at or below R$ 20.00
```

## Layout

```
src/price_monitor/
  stores.py     Steam and GOG collection
  db.py         PostgreSQL or SQLite (prices, alerts already sent)
  alerts.py     alert rule and Discord delivery
  collect.py    "collect" command
  analysis.py   dashboard tables (pandas)
  dashboard.py  Streamlit
  i18n.py       English and Portuguese texts
  sample.py     builds the simulated database
  health.py     collection issue checks
scripts/keep_awake.py   headless visit that keeps the dashboard awake
src/monitor_precos/dashboard.py   entrypoint kept for the existing Streamlit Cloud app
tests/          pytest; stores and Discord are mocked, no internet access
.github/workflows/
  collect.yml   daily collection
  tests.yml     ruff and tests on every push, with PostgreSQL
  keep-awake.yml  dashboard visit every 6 hours
```

The first version of the project used Portuguese table and column names. `db.connect` renames them in place on the first run (`migrate_legacy_schema`), keeping the history and the read-only role's grants.

`requirements.txt` is generated from `uv.lock` (`uv export --no-dev --no-hashes`) for Streamlit Cloud.

## Tests

```
uv run pytest
uv run ruff check
```

The tests cover parsing both stores' responses, a store being down or changing its format, saving without duplicates, the alert rule (fires, doesn't repeat, fires again), batches and refused messages, zero prices, the Discord message in both languages, the collection issue checks and their deduplication, the dashboard tables, the dashboard running headless in both languages (Streamlit `AppTest`), the legacy schema migration and hiding the password in logs. With `TEST_DATABASE_URL` set, the flow and the migration also run against a real PostgreSQL, in a temporary schema dropped at the end.
