from pydantic import BaseModel

from app.llm.base import LLMClient, LLMResponse
from app.tools.base import Tool


class FakeArgs(BaseModel):
    x: int


class FakeResult(BaseModel):
    value: int


class FakeTool(Tool):
    name = "fake_tool"
    description = "A fake tool for testing."
    input_schema = FakeArgs
    requires_approval = False

    def __init__(self):
        self.executed_with: list[int] = []

    def execute(self, args: FakeArgs) -> BaseModel:
        self.executed_with.append(args.x)
        return FakeResult(value=args.x * 2)


class ApprovalTool(Tool):
    name = "approval_tool"
    description = "A fake tool that requires approval."
    input_schema = FakeArgs
    requires_approval = True

    def __init__(self):
        self.executed_with: list[int] = []

    def execute(self, args: FakeArgs) -> BaseModel:
        self.executed_with.append(args.x)
        return FakeResult(value=args.x)


class FakeRegistry:
    def __init__(self, tools: dict[str, Tool]):
        self._tools = tools

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def get_tool_schemas(self) -> list[dict]:
        return [tool.to_ollama_schema() for tool in self._tools.values()]


class FakeLLMClient(LLMClient):
    def __init__(self, responses: list[LLMResponse]):
        self._responses = list(responses)
        self.calls: list[tuple[list[dict], list[dict] | None]] = []

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        self.calls.append((messages, tools))
        return self._responses.pop(0)
