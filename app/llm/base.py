import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class LLMProviderError(RuntimeError):
    """Raised when a configured LLM backend is unavailable or rejects a request."""


class LLMRateLimitError(LLMProviderError):
    def __init__(self, provider: str, *, retry_after_seconds: float | None = None, detail: str | None = None):
        self.provider = provider
        self.retry_after_seconds = retry_after_seconds
        message = f"{provider} is rate limited"
        if retry_after_seconds is not None:
            message = f"{message}; try again in {int(retry_after_seconds)} seconds."
        if detail:
            message = f"{message} {detail}"
        super().__init__(message)


@dataclass
class ToolCall:
    name: str
    arguments: dict
    # OpenAI-compatible APIs (Groq, Gemini, Nemotron) require every tool-role result
    # message to carry a tool_call_id matching the assistant's original tool_calls entry.
    # We generate a stable ID here regardless of backend for the agent loop.
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    # Opaque, provider-specific data that must be echoed back verbatim alongside this
    # exact tool call on a later turn, or that provider rejects the request.
    provider_metadata: dict | None = None


@dataclass
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMClient(ABC):
    """Abstract interface for a model backend. The app no longer depends on Ollama."""

    @abstractmethod
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        raise NotImplementedError
