# Architecture

Source of truth for the Personal AI Operating System. Update this before implementation
changes, not after.

## Vision

A modular, local-first (Ollama-only) Personal AI OS: Executive Assistant, Research
Assistant, Productivity Assistant, Knowledge Manager, Content Assistant, Automation
Platform, and Software Engineering Partner — built incrementally over years, not
generated all at once.

## Layers

```
Interfaces  →  Core Agent  →  Tools / Workflows  →  Infrastructure
```

- **Interfaces** (`app/interfaces/`) talk only to the user and to the Core Agent's API.
  No business logic. Currently: Terminal (`app/interfaces/terminal/cli.py`), a thin
  client that POSTs to the Core Agent's FastAPI endpoints. Future interfaces (Slack,
  Web UI, Voice) are additional clients of the same API — the Core Agent never changes
  to accommodate them.

- **Core Agent** (`app/agent/core_agent.py`) understands intent, manages conversation
  memory, and decides which Tool to invoke — via an LLM tool-calling loop. It knows
  tools exist and that some require human approval; it knows **nothing** about what any
  specific tool does (calendars, email, GitHub, etc.). That knowledge lives entirely
  inside Tool implementations. The Core Agent should stay small and largely unchanged
  as new Tools/Workflows are added.

- **Tools** (`app/tools/`) each perform one action and expose a common interface
  (`app/tools/base.py::Tool`): `name`, `description`, `input_schema` (Pydantic),
  `requires_approval`, `execute()`. They are auto-discovered at startup by
  `app/tools/registry.py::ToolRegistry` — adding a Tool means adding a module under
  `app/tools/`, with zero edits to the Core Agent or registry.

  A capability with multiple operations (e.g. Calendar: list/create/update/delete) is
  modeled as several small Tool instances sharing a backing provider/client, not one
  Tool with a branching `execute()` — this maps 1:1 onto how LLM tool-calling APIs
  expose named functions.

- **Workflows** (future: `app/workflows/`) coordinate multiple Tools for a multi-step
  job (Morning Briefing, Meeting Prep, Software Factory, ...). Not yet implemented —
  added when the first real workflow is needed.

- **Infrastructure** (`app/memory/`, `app/config/`, `app/llm/`) are shared services:
  DB-backed conversation memory and pending-approval state, environment-based settings,
  and the LLM client abstraction. Infrastructure is independent of any specific Tool or
  Workflow.

## Human Approval

Any Tool operation with external/mutating consequences declares `requires_approval =
True` on the Tool class. This is generic infrastructure the Core Agent enforces without
knowing what the tool does:

1. `CoreAgent.handle_message` runs an LLM tool-calling loop, auto-executing tools where
   `requires_approval` is `False`, feeding results back to the LLM.
2. On a tool call where `requires_approval` is `True`, the Core Agent stops, persists a
   `PendingConfirmation` row (survives process restarts), and returns
   `{"type": "confirmation_required", ...}` instead of executing.
3. The interface (Terminal today) shows the summary and asks the user to confirm.
4. `POST /chat/confirm` resolves it — `CoreAgent.resolve_confirmation` executes or
   cancels the tool, then calls the LLM once more with the tool result to produce the
   final natural-language reply.

## LLM / Tool-calling

`app/llm/base.py::LLMClient` is the abstraction the Core Agent depends on.
`app/llm/ollama_client.py::OllamaClient` is the only implementation — calls Ollama's
native `/api/chat` with a `tools` param built from each Tool's `input_schema` JSON
schema (`Tool.to_ollama_schema()`), and parses `tool_calls` out of the response.
Swapping models is an env var change (`OLLAMA_MODEL`); no code change. `qwen2.5:7b` is
the default because it handles structured tool-calling more reliably than smaller
models — verify with `ollama list`.

## Memory

`app/memory/` is DB-backed (Postgres in Docker Compose, SQLite in tests) and
Tool-agnostic:

- `ConversationStore` — per-conversation history. Stores both the human-readable
  `user`/`assistant` turns and the actual tool-call/tool-result exchanges (with real
  tool output, e.g. event ids) as `assistant`/`tool` rows with a `tool_calls` /
  `tool_name` payload. Both are needed: without persisting the actual tool results, a
  later turn only sees the model's own prose summary of a past action and has no real
  identifiers to act on — it ends up guessing (e.g. hallucinating an event id) when
  asked to update or delete something referenced from an earlier turn. `get_history()`
  reconstructs the full Ollama-shaped message list from both.
- `ConfirmationStore` — pending/approved/rejected tool-call confirmations.

No Tool or Workflow talks to the database directly; only these repositories do.

## Known model-quality limitation

`qwen2.5:7b` sometimes asks the user "shall I proceed?" in plain text before calling a
mutating tool, instead of just calling it and letting the system's own approval gate
handle confirmation (the system prompt explicitly tells it not to do this). This is a
prompt-following limitation of a 7B local model, not a gap in the approval
architecture — the server-side gate still fires correctly whenever the tool is
actually called, so nothing destructive can execute without it either way. The
practical effect is an occasional extra turn ("yes, delete it") before the model
issues the tool call. Worth revisiting if a stronger tool-calling model becomes
practical to run locally.

## Milestone 1 (current)

Terminal → Core Agent (FastAPI) → Ollama → Calendar Tool (mock provider) → response.
Calendar backend is `MockCalendarProvider` (in-memory, seeded with fake events) behind
`CalendarProvider` (`app/tools/calendar/providers/base.py`). Swapping in real Google
Calendar OAuth later means writing a `GoogleCalendarProvider` behind the same interface
— no changes to `CalendarTool`, the registry, or the Core Agent.

Supported requests: list today's events, check tomorrow-afternoon availability,
schedule a meeting (requires approval), delete a meeting (requires approval).

## Repository layout

Only directories that are actually populated exist; the rest of the long-term shape
(`app/workflows/`, `app/software_factory/`, `app/services/`, etc.) is added when first
needed, not stubbed out empty in advance.

```
app/
  agent/            Core Agent + prompts
  api/               FastAPI routes, request/response schemas, DI wiring
  config/            Pydantic Settings
  interfaces/
    terminal/         CLI client
  llm/               LLMClient abstraction + Ollama implementation
  memory/            SQLAlchemy models + repositories (conversation, confirmations)
  tools/
    base.py            Tool ABC
    registry.py         Auto-discovery
    calendar/           CalendarTool operations + providers (mock now, Google later)
docker/              Dockerfile, docker-compose.yml (app + postgres)
scripts/dev.sh        docker compose wrapper
tests/
  unit/                Tool, registry, Core Agent tests (fakes, no real LLM/DB)
  integration/          Full FastAPI request/response flow, incl. approval round-trip
  fakes.py              Shared FakeLLMClient / FakeTool / FakeRegistry test doubles
```

## Running locally

```
ollama pull qwen2.5:7b   # once
./scripts/dev.sh          # docker compose up --build (app + postgres)
docker compose -f docker/docker-compose.yml exec app python -m app.interfaces.terminal.cli
```

Ollama runs natively on the host (not containerized); the app container reaches it via
`http://host.docker.internal:11434`.
