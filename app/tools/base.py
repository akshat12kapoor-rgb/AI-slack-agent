from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

import structlog
from pydantic import BaseModel

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class ToolMetadata:
    """Packaged, read-only view of a Tool's routing metadata, for ToolRouter
    consumers (app/tools/routing/) — see Tool.metadata()."""

    category: str
    keywords: frozenset[str]
    verbs: frozenset[str]
    entities: frozenset[str]
    priority: float


class Tool(ABC):
    """A single callable capability exposed to the Core Agent's LLM.

    Every concrete Tool corresponds to exactly one function the model can call
    (e.g. "list_events", "delete_event") so it maps 1:1 onto Ollama's tool-calling
    schema. A capability with several operations (like Calendar) is modeled as
    several small Tool instances sharing a backing provider, not one Tool with
    a branching execute().
    """

    name: str
    description: str
    input_schema: type[BaseModel]
    requires_approval: bool = False

    # Routing metadata, consumed by ToolRouter implementations (app/tools/routing/)
    # to decide which tool schemas are worth sending to the LLM for a given
    # message rather than always sending every registered tool. Plain class
    # attributes -- the same mechanism name/description/requires_approval already
    # use, no new pattern to learn. A capability-level intermediate class (e.g.
    # GmailTool) sets category/keywords ONCE; every concrete tool in that
    # capability inherits them for free via ordinary Python attribute lookup and
    # only adds its own small delta (verbs/entities). See ARCHITECTURE.md for the
    # keyword/verb naming convention.
    category: ClassVar[str] = "general"
    keywords: ClassVar[frozenset[str]] = frozenset()
    verbs: ClassVar[frozenset[str]] = frozenset()
    entities: ClassVar[frozenset[str]] = frozenset()
    priority: ClassVar[float] = 1.0

    def __init_subclass__(cls, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
        if cls.category == "general" and not (cls.keywords or cls.verbs or cls.entities):
            logger.warning(
                "tool_missing_routing_metadata",
                tool_class=cls.__name__,
                hint=(
                    "set category/keywords/verbs/entities (directly, or by subclassing "
                    "a capability base like GmailTool) so this tool can be found once "
                    "tool schema filtering is active"
                ),
            )

    @abstractmethod
    def execute(self, args: BaseModel) -> BaseModel:
        raise NotImplementedError

    def metadata(self) -> ToolMetadata:
        return ToolMetadata(
            category=self.category,
            keywords=self.keywords,
            verbs=self.verbs,
            entities=self.entities,
            priority=self.priority,
        )

    def to_ollama_schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema.model_json_schema(),
            },
        }
