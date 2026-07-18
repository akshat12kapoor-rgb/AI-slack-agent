from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.tools.base import Tool


@dataclass(frozen=True)
class RoutingQuery:
    """Wraps the routing input as a dataclass rather than a bare string so a
    future router (e.g. a SemanticToolRouter wanting recent conversation history,
    or which interface/account the message came from) can add fields without a
    breaking signature change across every ToolRouter implementation. v1's
    KeywordToolRouter only ever reads `.text`.
    """

    text: str


@dataclass(frozen=True)
class RankedTool:
    tool: Tool
    score: float


class ToolRouter(ABC):
    """Decides which Tool schemas are worth sending to the LLM for a given
    message, so prompt size doesn't grow linearly with total tool count. Pure
    Python, deterministic, no LLM calls -- swappable strategy (keyword now,
    semantic/embedding-based later) behind this one interface.
    """

    def warm(self, tools: list[Tool]) -> None:
        """Optional one-time precomputation hook -- e.g. a future
        EmbeddingToolRouter building its embedding index once here, rather than
        recomputing it on every single request. No-op by default; KeywordToolRouter
        needs no precomputation, so it doesn't override this.
        """
        return None

    @abstractmethod
    def rank(self, query: RoutingQuery, tools: list[Tool]) -> list[RankedTool]:
        """Every given tool, scored and ordered highest-first. Callers (CoreAgent)
        decide the cutoff (top N / score threshold) -- routers only rank, never
        truncate.
        """
        raise NotImplementedError
