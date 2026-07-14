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
  No business logic. Each is an independent client of the same `/chat` +
  `/chat/confirm` endpoints — the Core Agent never changes to accommodate a new one:
  - Terminal (`app/interfaces/terminal/cli.py`) — a REPL, confirmations via typed y/n.
  - Slack (`app/interfaces/slack/bot.py`) — a `slack-bolt` Socket Mode app (no public
    URL needed), DM-only. Uses the Slack DM channel id as `conversation_id`, so
    per-user history works through the existing `ConversationStore` with zero changes.
    Confirmations render as Block Kit Approve/Reject buttons instead of typed y/n —
    each button carries the `confirmation_id` as its value; clicking it POSTs to
    `/chat/confirm` and the original message is edited in place to show the result.
    Runs as its own always-on container (`slack` service in `docker-compose.yml`), not
    a chat process, so it needs `restart: unless-stopped` like every long-running
    service — see "Running persistently" below.
  Future interfaces (Web UI, Voice) follow the same pattern.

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

## User timezone

`build_system_prompt()` (`app/agent/prompts.py`) tells the model the current time in
`Settings.user_timezone` (env var `USER_TIMEZONE`, an IANA name, default `"UTC"`) and
instructs it to resolve relative expressions ("8 AM", "tomorrow afternoon") in that
timezone, passing the matching UTC offset to tools. Without this, the model only knew
the current time in UTC and computed "8 AM tomorrow" as 08:00 UTC — which is 1:30 PM in
`Asia/Kolkata`, not 8 AM local time as the user meant. This is user-level context, not
calendar-specific knowledge, so it lives in the Core Agent's prompt, not in the
Calendar Tool.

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

It also still sometimes calls a mutating tool with a guessed or empty id instead of
looking the real one up first via the matching read/search tool, even though the
system prompt explicitly tells it not to (`app/agent/prompts.py`). This isn't
dangerous — the tool call fails cleanly against a nonexistent id rather than
silently mutating the wrong thing — but it's an extra round trip. In practice this
resolves itself once the real id is already in conversation history (e.g. after
listing emails/events earlier in the same conversation) — see the persisted
tool-call/tool-result rows described above.

## Tool-count vs. latency

Every `/chat` call sends the *entire* tool schema list to Ollama
(`ToolRegistry.get_tool_schemas()`), regardless of which tools the request actually
needs — there's no routing/filtering by capability. This was unnoticeable with ~4
Calendar tools; after Phase 2 added ~21 Gmail tools (25 total), a plain "hello" with
no tool call needed went from a couple of seconds to ~90 seconds on this machine,
since the model has to process the much larger schema payload before it can respond
at all. This will keep getting worse as more Tools are added in future phases.
Nothing to fix yet, but worth revisiting before adding many more tools — options
include grouping tools by capability and only sending the relevant subset per
request, or a cheaper first-pass router that decides which capability's tools are
even relevant before the main tool-calling call.

## Milestone 1 (current)

Terminal → Core Agent (FastAPI) → Ollama → Calendar Tool → response, against the
user's real Google Calendar.

Supported requests: list today's events, check tomorrow-afternoon availability,
schedule a meeting (requires approval), delete a meeting (requires approval).

### Calendar provider

`CalendarTool` (`app/tools/calendar/calendar_tool.py`) is wired to a provider chosen at
import time by `_build_provider()`, based on `Settings.calendar_provider`
(`app/config/settings.py`, env var `CALENDAR_PROVIDER`, default `"mock"`):

- `mock` → `MockCalendarProvider` (in-memory, seeded fake events) — the default, so
  tests and any local dev without Google credentials work with zero setup.
- `google` → `GoogleCalendarProvider` (`app/tools/calendar/providers/google_provider.py`)
  — the real Google Calendar API v3, operating on the user's `primary` calendar.
  `CalendarTool`, the registry, and the Core Agent needed **zero changes** to support
  this — proving out the abstraction boundary that was the point of shipping the mock
  first.

`docker-compose.yml` sets `CALENDAR_PROVIDER=google` for the running app.

### Google OAuth setup (one-time, per account)

Accounts are configured in `config/accounts.json` (tracked in git — it's metadata:
id/label/email/token_path, never a secret). Google credentials themselves live outside
git, under `secrets/` (gitignored):
- `secrets/credentials.json` — one OAuth "Desktop app" client from Google Cloud
  Console, reused across *every* account (see `app/accounts/`) — you just sign into a
  different Google account in the browser each time you authorize a new one.
- `secrets/<account_id>_token.json` (e.g. `secrets/token.json` for the original
  `personal` account) — produced by the consent flow below; contains the refresh token
  `get_google_credentials()` (`app/accounts/google_auth.py`) uses at runtime, shared by
  every Google-backed provider (Calendar, Gmail, ...) for that account.

The consent flow (`InstalledAppFlow.run_local_server()`) needs a real browser and a
real localhost port, so it runs on the **host**, not in Docker, via a throwaway venv
(the app's own dependencies target Python 3.12; this one-off script is fine on
whatever Python is on the host):

```
python3 -m venv .oauth-venv
.oauth-venv/bin/pip install google-auth-oauthlib google-api-python-client
.oauth-venv/bin/python scripts/google_account_auth.py --account personal
```

To connect a new account (e.g. `university`, `work`), add an entry to
`config/accounts.json` first, then run the same script with `--account <that id>`.

The script requests one fixed scope union (`calendar.events`, `gmail.readonly`,
`gmail.modify`, `gmail.compose`, `gmail.send`) regardless of which capabilities are
wired up yet, so one consent per account covers Calendar and every current/near-future
Gmail tool — no re-auth churn every time a new Gmail tool is added. Note: a token
minted before this scope union existed (e.g. the original `personal` token, granted
`calendar.events` only) keeps working for what it already has — `get_google_credentials()`
refreshes using whatever scopes are actually recorded on that token, never a broader
list than what was granted, since Google rejects a refresh that asks for more than the
refresh_token was issued for. To add Gmail access to an already-connected account,
re-run the consent script for that account id and approve the new scopes when Google's
consent screen shows them.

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
    slack/             Socket Mode bot client
  llm/               LLMClient abstraction + Ollama implementation
  memory/            SQLAlchemy models + repositories (conversation, confirmations)
  tools/
    base.py            Tool ABC
    registry.py         Auto-discovery
    calendar/           CalendarTool operations + providers (mock now, Google later)
docker/              Dockerfile, docker-compose.yml (postgres + app + slack)
scripts/dev.sh        docker compose wrapper
tests/
  unit/                Tool, registry, Core Agent, Slack Block Kit tests (fakes, no real LLM/DB/Slack)
  integration/          Full FastAPI request/response flow, incl. approval round-trip
  fakes.py              Shared FakeLLMClient / FakeTool / FakeRegistry test doubles
```

## Running locally

```
ollama pull qwen2.5:7b   # once
cp .env.example .env      # once, then fill in real Slack tokens (see below)
./scripts/dev.sh           # docker compose up --build (postgres + app + slack)
docker compose -f docker/docker-compose.yml exec app python -m app.interfaces.terminal.cli
```

Ollama runs natively on the host (not containerized); the app container reaches it via
`http://host.docker.internal:11434`.

### Slack setup (one-time)

Create a Slack app at api.slack.com/apps (From scratch):
1. Enable **Socket Mode** → generate an App-Level Token with `connections:write` scope
   (`xapp-...`).
2. **OAuth & Permissions** → Bot Token Scopes: `chat:write`, `im:history`, `im:read`,
   `im:write`.
3. **Event Subscriptions** → enable → subscribe to bot event `message.im`.
4. **Install to Workspace** → copy the Bot User OAuth Token (`xoxb-...`).
5. Put both in `.env` as `SLACK_APP_TOKEN` / `SLACK_BOT_TOKEN` (gitignored, same
   treatment as `secrets/`).

DM the bot in Slack once it's running — each DM channel becomes its own conversation
with full history, same as a terminal session.

## Running persistently

All three services (`postgres`, `app`, `slack`) have `restart: unless-stopped`, so
after one `docker compose up -d` Docker restarts anything that crashes on its own — no
need to re-run `docker compose up` by hand. To also survive a full Mac reboot, enable
Docker Desktop's own "Start Docker Desktop when you sign in" preference (Docker
Desktop → Settings → General) — that's an application-level preference for the user to
set, not something this repo controls.
