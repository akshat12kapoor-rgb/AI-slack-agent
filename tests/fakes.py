from pydantic import BaseModel

from app.llm.base import LLMClient, LLMResponse
from app.tools.base import Tool
from app.tools.routing.base import RankedTool, RoutingQuery, ToolRouter
from app.workflows.base import WorkflowDefinition
from app.workflows.engine import WorkflowRunResult
from app.workflows.routing.base import RankedWorkflow, WorkflowSelector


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

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def get_tool_schemas(self) -> list[dict]:
        return [tool.to_ollama_schema() for tool in self._tools.values()]


class FakeToolRouter(ToolRouter):
    """Returns a caller-supplied ranking (or a flat 1.0-score ranking of every tool
    if none is given), so CoreAgent tests can assert exactly which schemas get sent
    without depending on KeywordToolRouter's real scoring logic."""

    def __init__(self, ranking: list[RankedTool] | None = None):
        self._ranking = ranking
        self.warmed_with: list[Tool] | None = None

    def warm(self, tools: list[Tool]) -> None:
        self.warmed_with = tools

    def rank(self, query: RoutingQuery, tools: list[Tool]) -> list[RankedTool]:
        if self._ranking is not None:
            return self._ranking
        return [RankedTool(tool=tool, score=1.0) for tool in tools]


class FakeWorkflowRegistry:
    def __init__(self, workflows: dict[str, WorkflowDefinition]):
        self._workflows = workflows

    def get(self, name: str) -> WorkflowDefinition | None:
        return self._workflows.get(name)

    def all(self) -> list[WorkflowDefinition]:
        return list(self._workflows.values())


class FakeWorkflowSelector(WorkflowSelector):
    """Returns a caller-supplied ranking (or a flat 1.0-score ranking of every
    workflow if none is given), so CoreAgent tests can assert exactly when
    workflow invocation is triggered without depending on
    KeywordWorkflowSelector's real scoring logic."""

    def __init__(self, ranking: list[RankedWorkflow] | None = None):
        self._ranking = ranking

    def select(self, query: RoutingQuery, workflows: list[WorkflowDefinition]) -> list[RankedWorkflow]:
        if self._ranking is not None:
            return self._ranking
        return [RankedWorkflow(workflow=wf, score=1.0) for wf in workflows]


class FakeWorkflowEngine:
    """Records every start()/resolve_confirmation() call and returns a
    caller-supplied queue of results, so CoreAgent tests can assert it handed
    off correctly without exercising the real WorkflowEngine."""

    def __init__(self, results: list[WorkflowRunResult]):
        self._results = list(results)
        self.start_calls: list[tuple[WorkflowDefinition, dict, str | None]] = []
        self.confirmation_calls: list[tuple[str, bool]] = []

    def start(
        self, workflow: WorkflowDefinition, initial_input: dict, conversation_id: str | None = None
    ) -> WorkflowRunResult:
        self.start_calls.append((workflow, initial_input, conversation_id))
        return self._results.pop(0)

    def resolve_confirmation(self, confirmation_id: str, approved: bool) -> WorkflowRunResult:
        self.confirmation_calls.append((confirmation_id, approved))
        return self._results.pop(0)


class FakeLLMClient(LLMClient):
    def __init__(self, responses: list[LLMResponse]):
        self._responses = list(responses)
        self.calls: list[tuple[list[dict], list[dict] | None]] = []

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        self.calls.append((messages, tools))
        return self._responses.pop(0)
