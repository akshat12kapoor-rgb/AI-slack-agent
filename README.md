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
  .oauth-venv/bin/python scripts/google_calendar_auth.py
  ```
  This saves `secrets/token.json`, which the app reads at runtime. See
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#google-oauth-setup-one-time-per-machine)
  for details. Without this, set `CALENDAR_PROVIDER=mock` to use an in-memory fake
  calendar instead.

## Run it

```
./scripts/dev.sh
```

This starts Postgres and the FastAPI app (`http://localhost:8000`) via Docker Compose.
Ollama itself runs natively on the host and is reached via `host.docker.internal`.

In another terminal, talk to it:

```
docker compose -f docker/docker-compose.yml exec app python -m app.interfaces.terminal.cli
```

Try:
- "What's on my calendar today?"
- "Am I free tomorrow afternoon?"
- "Schedule a meeting tomorrow at 2 PM."
- "Delete tomorrow's meeting."

Creating, updating, or deleting events requires a `y`/`n` confirmation before it takes
effect.

## Tests

```
docker build -t jarvis-app -f docker/Dockerfile .
docker run --rm jarvis-app python -m pytest
```
