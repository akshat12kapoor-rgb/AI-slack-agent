from abc import ABC, abstractmethod

from pydantic import BaseModel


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

    @abstractmethod
    def execute(self, args: BaseModel) -> BaseModel:
        raise NotImplementedError

    def to_ollama_schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema.model_json_schema(),
            },
        }
