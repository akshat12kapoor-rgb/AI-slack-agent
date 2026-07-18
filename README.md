# JARVIS — Personal AI Operating System

A modular Personal AI OS. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the
full design and current state.

## Capabilities

Terminal / Slack → Core Agent → LLM → Calendar + Gmail Tools → natural-language
response, against your real Google account(s). See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the account abstraction and full tool
list (`gmail_search`, the `gmail_find_*` insight tools, unsubscribe, etc.).

## LLM provider

Switchable via `LLM_PROVIDER` in `.env` — no code changes:

- `ollama` (default) — fully local, free, needs [Ollama](https://ollama.com) running
  with `qwen2.5:7b` pulled: `ollama pull qwen2.5:7b`.
- `groq` — free tier, very fast (dedicated inference hardware). Set `GROQ_API_KEY`
  (from [console.groq.com](https://console.groq.com)) and optionally `GROQ_MODEL`
  (default `openai/gpt-oss-120b` — `llama-3.3-70b-versatile` was tried first but
  occasionally emits a tool-call syntax Groq's parser rejects outright).
- `gemini` — free tier, large context window. Set `GEMINI_API_KEY` (from
  [aistudio.google.com](https://aistudio.google.com)) and optionally `GEMINI_MODEL`
  (default `gemini-3-flash-preview` — older `gemini-2.0-flash`/`gemini-2.5-flash`
  have since aged out of the free tier; check
  [aistudio.google.com](https://aistudio.google.com) for what's currently free).

Groq/Gemini requests leave your machine (unlike Ollama) — same tradeoff as any cloud
API. Restart the `app` container after changing `LLM_PROVIDER` or any key.

## Prerequisites

- An LLM provider configured per above.
- Docker + Docker Compose.
- A Google Cloud project with the **Calendar API** and **Gmail API** both enabled
  (Console → APIs & Services → Library → enable each), and an OAuth "Desktop app"
  client — copy its downloaded JSON to `secrets/credentials.json` (gitignored).
- Accounts are listed in `config/accounts.json` (tracked — it's metadata, not secrets).
  For each account listed there, run the one-time consent flow on the host (not in
  Docker — it needs a real browser):
  ```
  python3 -m venv .oauth-venv
  .oauth-venv/bin/pip install google-auth-oauthlib google-api-python-client
  .oauth-venv/bin/python scripts/google_account_auth.py --account personal
  ```
  This requests Calendar + Gmail scopes together and saves the token to that account's
  configured path. See
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#google-oauth-setup-one-time-per-account)
  for details, including how to add a second account (university, work, ...). Without
  this, set `CALENDAR_PROVIDER=mock` / `GMAIL_PROVIDER=mock` to use in-memory fakes
  instead.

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
- "What unread emails do I have in my personal account?"
- "Find any newsletters in my inbox and unsubscribe from them."
- "Do I have any emails with a deadline coming up?"

Creating/updating/deleting events, and anything that changes your inbox (archive,
label, delete, draft, forward, unsubscribe), requires confirmation before it takes
effect — `y`/`n` in the terminal, Approve/Reject buttons in Slack.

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
