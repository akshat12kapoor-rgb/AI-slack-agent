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

`app/llm/base.py::LLMClient` is the abstraction the Core Agent depends on. Three
implementations, selected by `Settings.llm_provider` (env var `LLM_PROVIDER`:
`"ollama"` | `"groq"` | `"gemini"`) via `app/llm/factory.py::build_llm_client()` — the
single place provider selection happens, used by both the FastAPI DI layer
(`app/api/deps.py`) and the one Tool that needs its own LLM access
(`app/tools/gmail/insight_tools.py`'s classification fallback), so the if/elif isn't
duplicated:

- `OllamaClient` (`app/llm/ollama_client.py`) — calls Ollama's native `/api/chat`
  locally. Swapping models is an env var change (`OLLAMA_MODEL`); no code change.
  `qwen2.5:7b` is the default because it handles structured tool-calling more reliably
  than smaller models — verify with `ollama list`.
- `OpenAICompatibleClient` (`app/llm/openai_compatible_client.py`) — one implementation
  for *both* Groq and Gemini, since both expose an OpenAI-compatible chat-completions
  endpoint (`GROQ_API_KEY`/`GROQ_MODEL`, `GEMINI_API_KEY`/`GEMINI_MODEL`). Picked over
  writing two near-identical clients.

Every `Tool.to_ollama_schema()` (despite the name — it's really "OpenAI-shaped
function-calling schema", which Ollama's native format also happens to use) is
compatible with all three backends unchanged.

**A real compatibility gap, not just a config switch:** OpenAI-compatible APIs
(Groq, Gemini) *reject* any `role: "tool"` message whose `tool_call_id` doesn't match
the id on the assistant's original `tool_calls` entry — this isn't optional, calls
fail outright once a tool has been used in the conversation. Ollama's native format
doesn't require this (it matches by `name` instead), so `ToolCall` now always carries
an `id` (`app/llm/base.py`, generated by whichever `LLMClient` produced it if the
backend doesn't supply one), threaded through `CoreAgent`, `ConversationStore`
(`Message.tool_call_id`, new column), and `ConfirmationStore`
(`PendingConfirmation.tool_call_id`) so the same stored history works correctly
against any of the three backends interchangeably — including mid-conversation, if
you switch providers between turns.

**A second gap, Gemini-specific:** the OpenAI-compat request/response shape also
required a raw-dict-to-JSON-string fix for `arguments` in `OpenAICompatibleClient`
(Ollama's native format round-trips a dict; OpenAI-compatible APIs require that field
be a JSON-encoded string on the way back in, or the request is rejected on any turn
following a tool call). And Gemini's "thinking" models (`gemini-3-flash-preview`)
attach an opaque `extra_content.google.thought_signature` blob to each tool call that
*must* be echoed back verbatim on a later turn, or the request fails outright with
`INVALID_ARGUMENT`. `ToolCall.provider_metadata` (`app/llm/base.py`) carries this
opaque per-call blob through the same storage path as `tool_call_id` — `None` for
Ollama/Groq, populated only when a backend actually sends one.

**Free-tier model names age out.** `gemini-2.0-flash`/`gemini-2.5-flash` returned a
`0`-quota / retired error on the free tier by the time this was tested live —
`gemini-3-flash-preview` is what's currently free-tier eligible. Check
[aistudio.google.com](https://aistudio.google.com) for what's current before assuming
a model name from documentation (including this one) still works.

## Conversation history window

`CoreAgent` re-sends conversation history on every LLM call, and `_run_tool_loop`
makes up to `MAX_TOOL_ITERATIONS` (5) calls per turn — so unbounded history
multiplies straight into a provider's tokens-per-minute limit. Measured live: a
46-message Slack thread reached **~20,400 tokens per request (~102,000 per turn)**
and started 429ing. After windowing: **3,825 per request (~19,000 per turn)**, a
5.3x reduction on the same conversation.

`app/agent/history.py` selects the newest **complete conversation turns** that fit
an approximate token budget (`Settings.conversation_history_max_tokens`, default
3000; `0` disables it).

**Why turns, not messages.** A turn is one user message plus everything that
followed it until the next user message — assistant prose, assistant `tool_calls`,
tool results, and any post-approval messages `resolve_confirmation()` appended. It
is the smallest span that is *self-contained* under OpenAI-compatible tool-calling
rules: an assistant `tool_calls` message and its matching `tool` results are always
produced within one turn, so keeping or dropping whole turns can never orphan a
tool result from its call. Slicing on message boundaries needs a repair pass
afterwards and breaks the moment a new message shape appears — the same 400-causing
invariant documented under "LLM / Tool-calling" above.

**Approximate by design.** `estimate_tokens()` is `len(text) // 4` — no tokenizer
dependency, no per-model encoding table, deterministic and identical across
Ollama/Groq/Gemini. The budget exists to keep requests clear of a TPM ceiling, not
to pack them against it.

**Two deliberate properties.** The newest turn is always kept even if it alone
exceeds the budget — a turn can't be split without risking the pairing invariant,
so one oversized request beats dropping the exchange being answered. And windowing
affects only what is *sent*: `ConversationStore` remains the complete record, since
trimming is an LLM-request concern, not a memory one.

**Room for summarisation, not summarisation.** `select_recent_turns()` returns
`(kept, dropped)`. A future summariser condenses `dropped` into one synthetic
message and prepends it to `kept` — no change to turn-splitting, budgeting, or
`CoreAgent`. Nothing summarises today.

### A quota that history size does *not* fix

Diagnosing the above surfaced a separate limit worth recording: Gemini's free tier
caps `gemini-3-flash` at **20 `generateContent` requests per day**
(`GenerateRequestsPerDayPerProjectPerModel-FreeTier`). Since a single user turn can
cost up to 5 requests, that is as few as **four messages per day** — and it is a
request-count cap, so no amount of payload reduction affects it. The history window
is what makes Groq a viable alternative (a windowed request is ~3,900 tokens,
under Groq's measured 8,000 TPM free-tier limit; the untrimmed 20,400-token version
would not have fit), but the reason to switch off Gemini free tier is the daily
request cap, not payload size.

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

## Tool schema filtering (tool-count vs. latency)

Every `/chat` call used to send the *entire* tool schema list to the LLM
(`ToolRegistry.get_tool_schemas()`), regardless of which tools the request actually
needed. This was unnoticeable with ~4 Calendar tools; after Phase 2 added ~21 Gmail
tools (25 total), a plain "hello" with no tool call needed went from a couple of
seconds to ~90 seconds on this machine, since the model has to process the much
larger schema payload before it can respond at all.

This is now fixed by a `ToolRouter` that ranks tools by relevance to the current
message and sends only the top few, instead of every registered tool:

- `Tool` (`app/tools/base.py`) carries plain class-attribute routing metadata:
  `category`, `keywords`/`verbs`/`entities` (all `frozenset[str]`), and `priority`
  (a manual tie-breaking multiplier). These are ordinary Python class attributes, so
  a capability declares its shared metadata once on an intermediate base class
  (`GmailTool`, `CalendarTool`) and every concrete tool inherits it for free, adding
  only its own small delta (usually just `verbs`). `Tool.__init_subclass__` warns at
  import time if a new tool class is defined with zero routing signal at all.
  **Convention: keywords are lowercase singular nouns, verbs are bare infinitives**
  (`"delete"` not `"deleted"`/`"deleting"`) — keeps vocabulary consistent as more
  tools are added by more contributors over time.
- `ToolRouter` (`app/tools/routing/base.py`) is an ABC — `rank(RoutingQuery, tools) ->
  list[RankedTool]`, plus a `warm(tools)` no-op hook reserved for a future router
  that needs one-time precomputation (e.g. embeddings). Routers only rank; the
  caller decides the cutoff.
- `KeywordToolRouter` (`app/tools/routing/keyword_router.py`) is the only
  implementation today: tokenizes the query and scores each tool by weighted
  verb/keyword/entity overlap (verbs weighted highest as the strongest intent
  signal), scaled by `priority`. Pure string ops — deterministic, no I/O, no extra
  LLM call. A `SemanticToolRouter`/`EmbeddingToolRouter` can slot in later behind the
  same interface without touching `CoreAgent`.
- `CoreAgent` takes a `tool_router` in its constructor (defaults to
  `KeywordToolRouter()`) and calls `_select_tool_schemas(user_query)` **inside** the
  tool loop — re-selected on every iteration, not frozen once per turn, so a
  multi-step request that legitimately needs two unrelated capabilities in sequence
  isn't stuck with only the first iteration's guess. `Settings.tool_router_enabled`
  is a kill switch back to "send everything"; `tool_router_top_n` /
  `tool_router_min_score` tune the cutoff. If nothing clears the score floor, it
  falls back to the first `top_n` tools rather than sending zero.

Live-verified against Ollama for a Gmail-flavored query: filtered schema payload was
39% of the full 24-tool payload (14.8KB vs 5.8KB), and end-to-end latency dropped
from 60.3s to 16.8s. Filtering mostly wins by excluding whole unrelated capabilities
(e.g. dropping all of Calendar once "email" is mentioned), not by precisely picking
one tool out of twenty — that's expected and fine.

## Workflow Engine

`CoreAgent`'s tool loop (`app/agent/core_agent.py`) is a single execution model:
the LLM decides the next tool call, one at a time, based on live conversation state.
That's the right fit for open-ended requests, but it can't express a **repeatable,
predefined procedure** — a fixed multi-step sequence with its own retry/branching/
approval rules, decided once by a developer rather than improvised by the model on
every run. The Workflow Engine (`app/workflows/`) adds that as a second, separate
execution mode, alongside `CoreAgent`, not inside it.

**Planning vs. execution**, concretely:
- `WorkflowDefinition` (`app/workflows/base.py`) is the planning artifact — an
  immutable, developer-authored graph of `WorkflowStep`s, discovered by
  `WorkflowRegistry` (`app/workflows/registry.py`) the exact same way
  `ToolRegistry` discovers Tools: one module, one module-level instance, zero
  manual registration.
- `WorkflowEngine` (`app/workflows/engine.py`) is the execution side — a
  deterministic interpreter that walks the graph, resolving each step's tool via
  the existing `ToolRegistry` and calling it through a small shared helper,
  `execute_tool()` (`app/tools/execution.py`), that both `CoreAgent` and
  `WorkflowEngine` use for the "validate args, call `Tool.execute()`" step (each
  layers its own error-handling policy on top: `CoreAgent` turns a failure into a
  conversational message fed back to the LLM; `WorkflowEngine` retries it or
  follows `on_failure`). **It never calls an LLM to decide what happens next** —
  every branch, retry, and approval gate was already decided when the
  `WorkflowDefinition` was authored.

**Step shape** (`WorkflowStep`): `tool_name` + `build_args` (a plain Python
callable — no templating/expression language, same "deterministic, implemented
entirely in Python" philosophy as `KeywordToolRouter`'s scoring), `next` (the
unconditional continuation), an optional `condition` callable for dynamic
branching (called with the accumulated `WorkflowContext` after a step succeeds; a
non-`None` return overrides `next`), `on_failure` (a step to jump to once retries
are exhausted), and a `retry_policy` (`max_attempts`/`backoff_seconds`, defaulting
to no retry — explicit per-step opt-in, not automatic).

**Approval checkpoints reuse the existing gate, not a new one.** A step defers to
the resolved Tool's own `requires_approval` flag — the same flag `CoreAgent`
already checks — so nothing about workflows can bypass approval.
`requires_approval_override=True` can *add* a gate for a step that's risky in this
specific workflow's context; it can never remove one the Tool itself declares.

**Parallel execution (future, zero-cost hook only).** `WorkflowStep.next` is
already a tuple, not a single id, so the data model supports a step naming several
successors today. v1's engine still only ever follows one (`next[0]`) — building a
real concurrent scheduler now, with nothing yet exercising it, would be exactly the
overengineering this design deliberately avoided. Swapping in `asyncio.gather` (or
similar) for independent ready steps later is a pure `WorkflowEngine`-internal
change; `WorkflowStep`/`WorkflowDefinition` won't need to change shape for it —
same forward-compatible-dataclass pattern as `RoutingQuery` for `ToolRouter`.

**Integration surface — nothing existing changed shape:**
- `CoreAgent`: zero changes. It has no awareness workflows exist.
- `ToolRouter`: zero changes, and not consulted — a workflow step already names
  its exact tool explicitly, so there's no ambiguous natural-language query to
  rank against.
- `ConversationStore`: reused as-is (no new methods) — a run can optionally
  attach to a conversation for a coherent transcript; one with no caller-supplied
  `conversation_id` gets a synthetic one (`ensure_conversation`) so an approval
  checkpoint still has a valid row to attach to.
- `ConfirmationStore`: reused as-is except one additive, nullable
  `PendingConfirmation.workflow_run_id` column (same pattern as this session's
  earlier `tool_call_id`/`provider_metadata` additions) — the entire integration
  surface. `ConfirmationStore.create()` gained one optional keyword argument;
  every existing call site is unaffected. The Slack approval UI
  (`app/interfaces/slack/bot.py`) needed **zero** changes: a `confirmation_id` is
  opaque to it regardless of whether `CoreAgent` or `WorkflowEngine` created it.

**API surface** (`app/api/routes/workflows.py`): `POST /workflows/{name}/run` and
`POST /workflows/confirm`, mirroring `/chat` and `/chat/confirm` exactly.

**What this deliberately does not do yet**, matching the brief to build clean
interfaces without overengineering or autonomous behavior: no LLM-authored or
dynamic plan generation (a `WorkflowDefinition` is hand-authored Python, same as a
`Tool` subclass); no real concurrent execution (see above); no loop/for-each step
type (a workflow is a DAG of calls, not a general programming model); no
templating/expression language for arguments or conditions (plain callables cover
it). No first real `WorkflowDefinition` has been built yet either — this is
infrastructure, verified with an ad hoc workflow built from real Calendar tools
against a `MockCalendarProvider` (approval pause → resolve → completion, persisted
correctly in Postgres), not a committed example.

## Workflow discovery + invocation from CoreAgent

The Workflow Engine above had no way to get invoked except by already knowing a
workflow's exact name via `/workflows/{name}/run`. This layer lets `CoreAgent`
*notice* on its own that a conversational message matches a predefined workflow,
using the same deterministic, LLM-free pre-check pattern `ToolRouter` already
uses for tool schemas — not autonomous planning: the set of workflows stays fixed
and developer-authored, and the decision is a keyword match, never an LLM
judgment call.

- **Workflow metadata** (`WorkflowDefinition.category`/`keywords`/`priority`,
  `app/workflows/base.py`) is deliberately narrower than `ToolMetadata`
  (`app/tools/base.py`) — no verb/entity tiers. Workflows are coarse-grained
  ("run my morning briefing"), so one `keywords` set carries the whole signal.
  `WorkflowDefinition.__post_init__` warns (same intent as
  `Tool.__init_subclass__`, adapted to a dataclass-instance world since
  workflows are instances of one class, not a subclass hierarchy) when a
  workflow has no routing signal at all.
- **`WorkflowSelector`** (`app/workflows/routing/base.py`) is structurally
  identical to `ToolRouter`: `select(RoutingQuery, workflows) -> list[RankedWorkflow]`
  plus a `warm()` hook, reusing `ToolRouter`'s own `RoutingQuery` dataclass
  rather than duplicating it. `KeywordWorkflowSelector` scores by keyword
  overlap only (no verb/entity weighting, matching the narrower metadata).
  **This is the intended swap point for a future autonomous Planner** — anything
  implementing `WorkflowSelector` drops into `CoreAgent`'s constructor without
  `WorkflowEngine`, or this interface, ever needing to change: the engine never
  sees or depends on the selector, only on an already-chosen `WorkflowDefinition`.
- **`CoreAgent` wiring** (`app/agent/core_agent.py`) is three new constructor
  params — `workflow_engine`/`workflow_registry`/`workflow_selector` — all
  defaulting to `None`. If any is `None`, workflow invocation is fully disabled
  and `CoreAgent` behaves exactly as before, which is what makes this backward
  compatible for every existing construction site without touching them.
  `handle_message` runs the selector *before* building the tool-loop's message
  history at all; a match above `Settings.workflow_selector_min_score` hands the
  whole turn to `WorkflowEngine.start()` and translates its `WorkflowRunResult`
  into the existing `AgentTurnResult` shape (`completed → message`,
  `paused_for_approval → confirmation_required`, `failed → message` explaining
  why) — no new `AgentTurnResult` fields needed. `resolve_confirmation` gets one
  dispatch at the top: a confirmation with `PendingConfirmation.workflow_run_id`
  set delegates entirely to `WorkflowEngine.resolve_confirmation()`; a plain
  tool confirmation (`workflow_run_id` is `NULL`) falls through to the existing,
  untouched code path.
- A conversationally-triggered workflow always receives `{"message": user_message}`
  as its `initial_input` — a fixed, documented convention, not an
  argument-extraction DSL. A workflow's first step reads
  `ctx.initial_input["message"]` if it needs the raw text; one needing nothing
  just ignores it.
- `Settings.workflow_selector_min_score` defaults to **0.2**, not higher, based
  on live measurement: `KeywordWorkflowSelector` normalizes by the query's
  *total* word count (same approach as `KeywordToolRouter`), so a realistic
  phrase like "please schedule a checkin on my calendar" (2 keyword hits out of
  7 words) only scores ~0.29 — an initially-chosen 0.35 floor would have
  silently never triggered on real sentences. Still meaningfully more
  conservative than `tool_router_min_score`'s 0.0: picking the wrong tool
  subset just costs prompt size, picking the wrong workflow hands over the
  whole turn to a multi-step procedure the user didn't ask for.

Live-verified end-to-end: a `CoreAgent` wired with a real `KeywordWorkflowSelector`
and an ad hoc calendar workflow correctly routed a matching message straight to
`WorkflowEngine` (zero LLM calls), paused for approval, resumed on confirmation,
persisted the outcome into `ConversationStore`, and a *non-matching* message still
went through the ordinary LLM tool-calling loop unchanged.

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

## Phase 2 — Account abstraction + Gmail

Adds Gmail as a second capability, on top of a new account abstraction
(`app/accounts/`) designed so both Calendar and Gmail — and any future account-scoped
capability — share one OAuth flow per real-world Google account rather than each
capability reinventing it.

### Account abstraction

`Account` (`app/accounts/models.py`): `id` (short slug, e.g. `"personal"` — the value
Gmail tools accept), `label`, `email`, `token_path`. `AccountRegistry`
(`app/accounts/registry.py`) loads `config/accounts.json` and resolves accounts by id;
`get_account_registry()` is cached like `get_settings()`/`get_tool_registry()` already
are. `get_google_credentials(account)` (`app/accounts/google_auth.py`) is the shared
load/refresh/persist logic both `GoogleCalendarProvider` and `GoogleGmailProvider`
call — see "Google OAuth setup" above.

Calendar deliberately stays single-account for now (resolves `Settings.default_account`
at import time, same as before) — only its credential-loading code was unified, not its
tool schemas. Gmail is the first genuinely multi-account capability: every Gmail tool
takes `account` as an input field and resolves its provider **per call**, lazily, via
`get_gmail_provider()` (`app/tools/gmail/provider_factory.py`) — the key structural
difference from Calendar's single eager provider built at import time. The LLM learns
which account ids are valid from `build_system_prompt()` (`app/agent/prompts.py`),
which lists configured accounts the same way it already surfaces `user_timezone` —
generic user-context, not Gmail-specific, so this doesn't touch the Core Agent itself.

### Gmail tools

21 tools across `app/tools/gmail/{read,summarize,insight,mutate,compose,unsubscribe}_tools.py`,
all auto-discovered by the same `ToolRegistry.discover()` Calendar already uses — zero
registry or Core Agent changes. Every mutating tool (`gmail_archive`, `gmail_mark_read`,
`gmail_add_label`, `gmail_remove_label`, `gmail_delete`, `gmail_draft_reply`,
`gmail_forward`, `gmail_unsubscribe`, `gmail_bulk_unsubscribe`) sets
`requires_approval = True`; the existing generic approval gate needed no changes either.
`gmail_delete` moves to Trash, not permanent erasure.

Nearly every read-shaped tool (`gmail_list_unread`, `gmail_search`,
`gmail_summarize_today`/`_range`, all six `gmail_find_*`) is really
`provider.search()` with different `SearchCriteria` defaults, not separate provider
logic. `EmailSummary` (list/search results) never carries the full body — only
`gmail_read_email` does, via `EmailDetail`, and even then the body is HTML-stripped and
truncated (~4000 chars) at the provider layer. `GoogleGmailProvider.search()`/list
calls always fetch Gmail's `format="metadata"` (headers + Gmail's own `snippet`), never
the full message.

The six `gmail_find_*` tools (`app/tools/gmail/insight_tools.py`) use a shared
heuristic-then-LLM-fallback engine (`app/tools/gmail/classification.py`): cheap
deterministic checks (keywords, sender patterns, structural signals like "sent by the
account owner and aged past N days") decide the clear cases for free; only genuinely
ambiguous candidates go into **one batched** LLM call — never one call per email — fed
only sender/subject/snippet, never full bodies. This is a Tool calling `LLMClient`
directly inside its own `execute()`, entirely separate from the Core Agent's own
tool-calling loop; the Core Agent stays unaware it happens.

Newsletter detection (`app/tools/gmail/newsletter.py`) is pure logic against RFC 2369
`List-Unsubscribe`/`List-Id` headers — deliberately not sender-pattern guessing.
`gmail_unsubscribe`/`_bulk_unsubscribe` parse `List-Unsubscribe` (+ RFC 8058
`List-Unsubscribe-Post` for one-click) to either POST/GET the exact URL found in that
message's own headers, or send a `mailto:` unsubscribe request via
`GmailProvider.send_email()` — the one capability not otherwise needed by any other
tool.

### Gmail provider

Same `mock`/`google` switch as Calendar, via `Settings.gmail_provider`
(env var `GMAIL_PROVIDER`, default `"mock"`). `MockGmailProvider` (in-memory, seeded
with a varied fake inbox — an actionable request, a newsletter, an invoice, a travel
confirmation, a sent-awaiting-reply message) is the default so tests and local dev work
with zero setup. `GoogleGmailProvider` (`app/tools/gmail/providers/google_provider.py`)
is the real Gmail API v1 implementation; `docker-compose.yml` sets
`GMAIL_PROVIDER=google` for the running app.

Two real bugs caught only by testing against a real inbox, not synthetic data:
- HTML body extraction left `<style>`/`<script>` block *contents* behind as visible
  text — a plain tag-strip only removes the tags, not what's between them. Now strips
  those blocks entirely first, and HTML-unescapes the result (`&nbsp;` etc.).
- With 25 tools now registered (21 Gmail + 4 Calendar), the full tool schema sent on
  every `/chat` call got large enough that some real requests exceeded the LLM
  client's original 120s timeout — bumped to a configurable
  `Settings.llm_timeout_seconds` (default 300s). See "Tool schema filtering" above
  for the actual fix to the underlying payload-size problem.

## Phase 3 — Filesystem + Git (software engineering capabilities)

Two new capabilities following the exact Provider → Tool pattern Calendar and Gmail
already use, so JARVIS can act on code as well as on personal data. Neither required
any change to `CoreAgent`, `ToolRegistry`, `WorkflowEngine`, or the approval flow —
adding a capability really is just adding modules under `app/tools/`.

### Workspace (`app/tools/workspace.py`)

`Workspace` is a small **value object**: the validated project roots JARVIS may
touch, plus the path resolution every capability needs to stay inside them. It has
exactly two operations — `resolve(path)` and `resolve_relative(base, path)` — and a
`roots` property. It resolves a path to absolute + **symlink-resolved** form and
verifies it lands under a configured root; symlink resolution is the part that
actually matters, since checking the raw path string would let a symlink placed
inside the workspace point outside it and slip through.

It was introduced *after* Filesystem and Git shipped, on evidence rather than
anticipation: both providers had independently grown the same `roots` field and the
same sandbox call, and Git had additionally grown its own repo-relative join
(`resolved_repo / p`, then re-validate) — workspace logic living inside a git
provider, which the next capability taking sub-root-relative arguments would have
had to reinvent. That join is now `Workspace.resolve_relative()`, which validates
the *joined* result, so a traversal escaping the workspace is rejected regardless of
what `base` is.

`get_workspace()` (`@lru_cache`) is the single place workspace configuration is
read, so capabilities can't drift apart on it; both `filesystem_tools.py` and
`git_tools.py` build their providers from it.

**Deliberately *not* an execution context.** It resolves and validates paths and
does nothing else. Capabilities that later need a cwd, an environment, or a
long-lived process (Terminal, LSP, build systems) should own that themselves rather
than growing it here.

**Deliberately no `repo_root()`.** Repository discovery was considered and left out:
only Git would use it today, `git -C` already resolves the repo itself, and adding
it would make the value object know git exists. It goes in when a second capability
creates real pressure for it — the same standard that justified `Workspace` itself.
Implementing the refactor confirmed the call: nothing in either provider got simpler
for having it.

`Workspace` holds *roots* (plural), matching the existing `Settings.workspace_roots`
shape, rather than modelling one project each with a registry above it. Whether a
workspace is "one project" or "the sandbox boundary" is a real question — but it's
one Terminal/LSP/build systems will answer with evidence, and splitting into two
abstractions now would add a second concept with no current pressure.

`Settings.workspace_roots` (`WORKSPACE_ROOTS`, a JSON array string) is **empty by
default — fail closed**: with nothing configured, every filesystem and git operation
raises `PermissionError`. There is no per-tool opt-out.

`Settings.workspace_excludes` (`WORKSPACE_EXCLUDES`, default
`[".env", ".env.*", "secrets", ".git"]`) denies matching names **regardless of
root — deny beats allow**. Matched with `fnmatch` against each *path component*, so
one pattern covers a name wherever it appears at any depth, and checked against the
*resolved* path so a symlink with an innocuous name can't reach an excluded file.
Matching ignores case, because on macOS `.ENV` opens `.env`. `search_files` and
`search_text` check every file they find, not just the directory they start from.

Excludes exist because roots are necessarily coarse. Compose mounts the user's whole
`~/Desktop/projects` tree at `/srv/app/projects` so JARVIS can work across all their
projects — but that tree *contains the JARVIS repo*, so the root alone would expose
`.env` (Groq/Gemini API keys, both Slack tokens) and `secrets/` (Google OAuth refresh
token). That matters more than it would elsewhere because JARVIS reads emails and
files: both are untrusted content, and a prompt injection in either could otherwise
talk it into exfiltrating credentials to Slack.

Excluding `.git` blocks reading `.git/config` via `read_file` but does **not** break
the Git tools — they pass a repository root to `git -C`, never a path inside `.git`.
Live-verified after repointing: all six projects listable; `JARVIS/.env`,
`secrets/token.json`, `secrets/credentials.json`, `.git/config`, and `/etc/passwd`
all rejected; `git_status`/`git_log` still working on the JARVIS repo itself.

**The roots must also be named in the system prompt.** Tool schemas say paths must be
"within a configured workspace root" but not what the roots *are*, so the model
guessed `.`, `~`, and `Desktop` and every call failed the sandbox check — observed
live twice. `_describe_workspace()` (`app/agent/prompts.py`) injects the actual roots
and exclusions, without which these tools are effectively unusable.

**Known limitation, documented rather than defended against:** if a configured root
sits *inside* an outer git repo, `git`'s own upward directory search could still
find that outer repo's `.git`. Mitigated by convention (point roots at real repo
roots), not by extra code.

### Filesystem (`app/tools/filesystem/`)

`FilesystemProvider` ABC + `LocalFilesystemProvider`. Unlike Calendar/Gmail there's
no Mock/Real split — there's no external API to fake, so tests point the one real
implementation at pytest's `tmp_path` (via a `Workspace` rooted there). Every
provider method routes through `Workspace.resolve()`; no code path touches a path
without it.

| Tool | Approval | Notes |
|---|---|---|
| `read_file`, `list_directory`, `search_files`, `search_text` | no | read-only |
| `write_file` | **yes** | fails if the file doesn't exist → "use create_file" |
| `create_file` | **yes** | fails if it does exist → "use write_file" |

The write/create split is deliberate: it makes an accidental silent overwrite via the
wrong tool impossible rather than merely unlikely.

### Git (`app/tools/git/`)

`GitProvider` ABC + `LocalGitProvider`, shelling out to the real `git` binary via
`subprocess.run()` with **argument lists only — never `shell=True`, never a
string-built command**, since repo paths, file paths, and commit messages can all
originate from LLM-controlled tool arguments. `git log` parsing uses non-printable
field/record separators (`\x1f`/`\x1e`) so a commit message containing `|` or `,`
can't be mistaken for a delimiter.

| Tool | Approval |
|---|---|
| `git_status`, `git_diff`, `git_log`, `git_branch` | no |
| `git_init`, `git_stage`, `git_commit` | **yes** |

`git_stage` is gated even though staging is trivially reversible — "all mutating
operations" taken literally, matching the existing precedent of gating
reversible-but-stateful actions like `gmail_mark_read`.

`git_init` was added after the tools' first real use, which exposed the gap: JARVIS
could stage and commit but never *start* a project. It is idempotent on an existing
repository and creates the directory (including parents), since `git init <path>`
does.

Adding it surfaced a latent bug its own tests caught immediately. A freshly
initialised repository has an **unborn `HEAD`**, so `rev-parse --abbrev-ref HEAD`
fails outright ("ambiguous argument 'HEAD'") — meaning `git_status` and `git_branch`
would have errored on *every* newly scaffolded project. Both now read the branch via
`branch --show-current`, which works before the first commit, and `git_log` returns
an empty list rather than raising, since an empty history is not an error.

`python:3.12-slim` ships no `git` binary, so `docker/Dockerfile` now installs it.
(Caught live: the first end-to-end run failed with `[Errno 2] No such file or
directory: 'git'` because the Compose image hadn't been rebuilt after the Dockerfile
change — the test image had been, which is exactly why the unit tests passed while
the real app didn't.)

### Demo workflow (`app/workflows/library/file_update_and_commit.py`)

`read_file` → `write_file` → `git_diff` → `git_stage` → `git_commit`, the first
committed `WorkflowDefinition`. It deliberately chains **three separate approval
checkpoints** in one run rather than collapsing them: each tool's own
`requires_approval` stays honest and independent, and a workflow pausing/resuming
correctly three times is itself the useful validation.

Its `category`/`keywords` are left at defaults on purpose — its `initial_input`
needs exact structured parameters (real path, real file content, real repo path) no
conversational message plausibly supplies, so it's meant for direct
`POST /workflows/file_update_and_commit/run` invocation, not `WorkflowSelector`
auto-invocation. The resulting `workflow_missing_routing_metadata` warning at import
is expected, and noted in a code comment rather than suppressed.

Live-verified against a real git repo: paused at write → approved → paused at stage
→ approved → paused at commit → approved → completed, producing a real commit
(`git log` confirms) with the file updated and a clean working tree.

## Repository layout

Only directories that are actually populated exist; the rest of the long-term shape
(`app/software_factory/`, `app/services/`, etc.) is added when first needed, not
stubbed out empty in advance.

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
