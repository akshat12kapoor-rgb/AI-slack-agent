import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    name: str
    arguments: dict
    # OpenAI-compatible APIs (Groq, Gemini) require every tool-role result message
    # to carry a tool_call_id matching the assistant's original tool_calls entry --
    # calls fail outright otherwise. Ollama's native format doesn't supply one, so
    # every LLMClient generates a stable id here regardless of backend.
    id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMClient(ABC):
    """Abstract interface for a local model backend. Ollama is the only implementation,
    but the Core Agent depends on this interface, not on Ollama directly."""

    @abstractmethod
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        raise NotImplementedError
