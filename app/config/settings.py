from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


SUPPORTED_LLM_PROVIDERS = {"gemini", "groq", "nemotron"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: str = "gemini"  # "gemini" | "groq" | "nemotron"
    fallback_llm_provider: str = "gemini"
    # Grows with the tool count -- the full tool schema list is sent on every call.
    llm_timeout_seconds: float = 300.0
    llm_retry_backoff_seconds: float = 2.0

    groq_api_key: str = ""
    # llama-3.3-70b-versatile occasionally emits a non-standard tool-call syntax.
    # Groq's parser rejects outright (400 tool_use_failed) -- gpt-oss-120b has been
    # reliable with structured tool_calls in testing.
    groq_model: str = "openai/gpt-oss-120b"

    gemini_api_key: str = ""
    # gemini-2.0-flash/gemini-2.5-flash have aged out of the free tier (0 quota /
    # retired) since this default was first picked -- gemini-3-flash-preview is
    # what's currently free-tier eligible as of this writing.
    gemini_model: str = "gemini-3-flash-preview"

    nemotron_api_key: str = ""
    nemotron_model: str = "nvidia/llama-3.1-nemotron-70b-instruct"

    database_url: str = "postgresql+psycopg://jarvis:jarvis@localhost:5432/jarvis"
    log_level: str = "INFO"
    user_timezone: str = "UTC"

    accounts_config_path: str = "config/accounts.json"
    default_account: str = "personal"

    calendar_provider: str = "mock"
    gmail_provider: str = "mock"

    slack_bot_token: str = ""
    slack_app_token: str = ""
    slack_alert_channel: str = ""
    google_token_warning_days: int = 7

    # Tool Schema Filtering (see ARCHITECTURE.md) -- kill switch + tuning knobs for
    # the ToolRouter that picks which tool schemas get sent to the LLM each call.
    tool_router_enabled: bool = True
    # 5, not 10: measured 2468 -> 1658 tokens per request at 37 registered tools,
    # which is ~4 requests per minute instead of ~3 against Groq's 8000 TPM free
    # tier. Tool schemas are the single largest fixed cost in a request, and the
    # scoring is precise enough at this tool count that ranks 6-10 were rarely
    # the tool actually chosen.
    tool_router_top_n: int = 5
    tool_router_min_score: float = 0.0

    # Workflow discovery/invocation (see ARCHITECTURE.md) -- kill switch + score
    # floor for the WorkflowSelector that decides whether a conversational message
    # matches a predefined workflow well enough to hand the turn to WorkflowEngine.
    # Higher floor than tool_router_min_score deliberately: picking the wrong tool
    # subset just costs prompt size, picking the wrong workflow hands over the
    # whole turn to a multi-step procedure the user didn't ask for. 0.2, not
    # higher, because KeywordWorkflowSelector normalizes by the query's *total*
    # word count -- live-verified that a realistic phrase ("please schedule a
    # checkin on my calendar", 2 keyword hits out of 7 words) scores ~0.29, so a
    # higher floor like 0.35 would silently never trigger on real sentences.
    workflow_selector_enabled: bool = True
    workflow_selector_min_score: float = 0.2

    # Conversation history window (see ARCHITECTURE.md). CoreAgent re-sends the
    # history on every LLM call, up to MAX_TOOL_ITERATIONS times per turn, so
    # unbounded history multiplies straight into the provider's tokens-per-minute
    # limit -- a 46-message Slack thread reached ~20k tokens per request (~100k
    # per turn) and started 429ing on Gemini live. 3000 keeps a full request near
    # ~5k tokens including tool schemas, which fits even Groq's tight 8k TPM free
    # tier (measured from its live rate-limit headers). Truncation is by whole
    # conversation turns, so this is approximate by design. 0 disables trimming.
    conversation_history_max_tokens: int = 3000

    # Filesystem/Git sandboxing (see ARCHITECTURE.md) -- every path either
    # capability touches must resolve under one of these roots. Empty by
    # default: fail closed, so filesystem/git tools refuse everything until
    # explicitly configured (JSON array string, e.g. WORKSPACE_ROOTS=["/srv/app/workspace"]).
    workspace_roots: list[str] = []
    # Denied regardless of root -- deny beats allow. Matched with fnmatch against
    # each *path component*, so one pattern covers a name wherever it appears.
    # Roots are necessarily coarse (a whole projects directory); these are what
    # keep credentials unreachable when a root legitimately contains something
    # sensitive -- e.g. pointing a root at ~/Desktop/projects, which contains
    # JARVIS's own .env and secrets/. That matters more than usual here because
    # JARVIS reads emails and files: both are untrusted content, and a prompt
    # injection in either could otherwise talk it into reading credentials out.
    workspace_excludes: list[str] = [".env", ".env.*", "secrets", ".git"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def refresh_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()


def normalize_llm_provider(provider: str) -> str:
    value = (provider or "").strip().lower()
    if value not in SUPPORTED_LLM_PROVIDERS:
        raise ValueError(f"Unsupported LLM provider '{provider}'. Supported: {sorted(SUPPORTED_LLM_PROVIDERS)}")
    return value


def set_active_llm_provider(provider: str, *, persist: bool = True) -> Settings:
    normalized = normalize_llm_provider(provider)
    if persist:
        env_path = Path(".env")
        lines = env_path.read_text().splitlines() if env_path.exists() else []
        updated = False
        for index, line in enumerate(lines):
            key = line.split("=", 1)[0].strip()
            if key.lower() in {"llm_provider", "LLM_PROVIDER"}:
                lines[index] = f"LLM_PROVIDER={normalized}"
                updated = True
                break
        if not updated:
            lines.append(f"LLM_PROVIDER={normalized}")
        env_path.write_text("\n".join(lines) + "\n")
    refresh_settings()
    return get_settings()
