# JARVIS — Personal AI Operating System

A modular, local-first Personal AI OS running entirely on Ollama. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full design and current state.

## Milestone 1

Terminal → Core Agent → Ollama → Calendar Tool (mock) → natural-language response.

## Prerequisites

- [Ollama](https://ollama.com) installed and running locally, with `qwen2.5:7b` pulled:
  ```
  ollama pull qwen2.5:7b
  ```
- Docker + Docker Compose.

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
