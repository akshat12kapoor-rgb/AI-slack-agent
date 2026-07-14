# JARVIS — Personal AI Operating System

A modular, local-first Personal AI OS running entirely on Ollama. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full design and current state.

## Milestone 1

Terminal → Core Agent → Ollama → Calendar Tool → natural-language response, against
your real Google Calendar.

## Prerequisites

- [Ollama](https://ollama.com) installed and running locally, with `qwen2.5:7b` pulled:
  ```
  ollama pull qwen2.5:7b
  ```
- Docker + Docker Compose.
- A Google Cloud project with the Calendar API enabled and an OAuth "Desktop app"
  client — copy its downloaded JSON to `secrets/credentials.json` (gitignored), then
  run the one-time consent flow on the host (not in Docker — it needs a real browser):
  ```
  python3 -m venv .oauth-venv
  .oauth-venv/bin/pip install google-auth-oauthlib google-api-python-client
  .oauth-venv/bin/python scripts/google_account_auth.py --account personal
  ```
  This saves `secrets/token.json`, which the app reads at runtime. See
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#google-oauth-setup-one-time-per-machine)
  for details. Without this, set `CALENDAR_PROVIDER=mock` to use an in-memory fake
  calendar instead.

## Run it

```
cp .env.example .env   # once — fill in real Slack tokens if you want the Slack interface
./scripts/dev.sh
```

This starts Postgres, the FastAPI Core Agent (`http://localhost:8000`), and the Slack
bot via Docker Compose. Ollama itself runs natively on the host and is reached via
`host.docker.internal`. All three containers have `restart: unless-stopped`, so once
they're up you don't need to re-run `docker compose up` — Docker restarts anything
that crashes on its own. To also survive a full reboot, turn on Docker Desktop's
"Start Docker Desktop when you sign in" setting (Settings → General).

In another terminal, talk to it via the CLI:

```
docker compose -f docker/docker-compose.yml exec app python -m app.interfaces.terminal.cli
```

Or via Slack — see [Slack setup](#slack-setup) below, then just DM the bot.

Try:
- "What's on my calendar today?"
- "Am I free tomorrow afternoon?"
- "Schedule a meeting tomorrow at 2 PM."
- "Delete tomorrow's meeting."

Creating, updating, or deleting events requires confirmation before it takes effect —
`y`/`n` in the terminal, Approve/Reject buttons in Slack.

## Slack setup

Create a Slack app at [api.slack.com/apps](https://api.slack.com/apps) (From scratch),
then:
1. Enable **Socket Mode** → generate an App-Level Token with `connections:write` scope
   (`xapp-...`). No public URL or tunnel needed.
2. **OAuth & Permissions** → Bot Token Scopes: `chat:write`, `im:history`, `im:read`,
   `im:write`.
3. **Event Subscriptions** → enable → subscribe to bot event `message.im`.
4. **Install to Workspace** → copy the Bot User OAuth Token (`xoxb-...`).
5. Put both tokens in `.env` as `SLACK_APP_TOKEN` / `SLACK_BOT_TOKEN` (gitignored —
   never commit real tokens).
6. `docker compose -f docker/docker-compose.yml up -d --build slack` (or just rerun
   `./scripts/dev.sh`), then DM the bot in Slack.

## Tests

```
docker build -t jarvis-app -f docker/Dockerfile .
docker run --rm jarvis-app python -m pytest
```
