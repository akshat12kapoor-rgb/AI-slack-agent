from datetime import datetime, timezone

from pydantic import BaseModel

from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.tools.base import Tool
from app.workflows.base import RetryPolicy, WorkflowDefinition, WorkflowStep
from app.workflows.engine import WorkflowEngine
from app.workflows.runs import WorkflowRunStore
from tests.fakes import ApprovalTool, FakeArgs, FakeRegistry, FakeResult, FakeTool, FakeWorkflowRegistry


class DatetimeResult(BaseModel):
    seen_at: datetime


class DatetimeTool(Tool):
    name = "datetime_tool"
    description = "Returns a result with a native datetime field."
    input_schema = FakeArgs
    requires_approval = False

    def execute(self, args: FakeArgs) -> BaseModel:
        return DatetimeResult(seen_at=datetime.now(timezone.utc))


class FlakyTool(Tool):
    name = "flaky_tool"
    description = "Fails a fixed number of times before succeeding."
    input_schema = FakeArgs
    requires_approval = False

    def __init__(self, fail_times: int):
        self._fail_times = fail_times
        self.attempts = 0

    def execute(self, args: FakeArgs) -> BaseModel:
        self.attempts += 1
        if self.attempts <= self._fail_times:
            raise RuntimeError("transient failure")
        return FakeResult(value=args.x)


class AlwaysFailsTool(Tool):
    name = "always_fails_tool"
    description = "Always raises."
    input_schema = FakeArgs
    requires_approval = False

    def execute(self, args: FakeArgs) -> BaseModel:
        raise RuntimeError("permanent failure")


def make_engine(db_session, tools, workflows):
    return WorkflowEngine(
        tool_registry=FakeRegistry(tools),
        workflow_registry=FakeWorkflowRegistry(workflows),
        workflow_run_store=WorkflowRunStore(db_session),
        confirmation_store=ConfirmationStore(db_session),
        conversation_store=ConversationStore(db_session),
    )


def test_sequential_workflow_runs_to_completion(db_session):
    tool_a = FakeTool()
    tool_b = FakeTool()
    tool_b.name = "tool_b"
    workflow = WorkflowDefinition(
        name="seq",
        description="",
        start_step_id="a",
        steps={
            "a": WorkflowStep(
                id="a", tool_name="fake_tool", build_args=lambda ctx: {"x": ctx.initial_input["x"]}, next=("b",)
            ),
            "b": WorkflowStep(
                id="b", tool_name="tool_b", build_args=lambda ctx: {"x": ctx.results["a"]["value"]}
            ),
        },
    )
    engine = make_engine(db_session, {"fake_tool": tool_a, "tool_b": tool_b}, {"seq": workflow})

    result = engine.start(workflow, {"x": 3})

    assert result.type == "completed"
    assert tool_a.executed_with == [3]
    assert tool_b.executed_with == [6]


def test_conditional_branch_is_taken_based_on_step_result(db_session):
    tool_a = FakeTool()
    tool_big = FakeTool()
    tool_big.name = "tool_big"
    tool_small = FakeTool()
    tool_small.name = "tool_small"

    def route(ctx):
        return "big" if ctx.results["a"]["value"] >= 10 else "small"

    workflow = WorkflowDefinition(
        name="branch",
        description="",
        start_step_id="a",
        steps={
            "a": WorkflowStep(
                id="a",
                tool_name="fake_tool",
                build_args=lambda ctx: {"x": ctx.initial_input["x"]},
                condition=route,
            ),
            "big": WorkflowStep(id="big", tool_name="tool_big", build_args=lambda ctx: {"x": 1}),
            "small": WorkflowStep(id="small", tool_name="tool_small", build_args=lambda ctx: {"x": 1}),
        },
    )
    engine = make_engine(
        db_session,
        {"fake_tool": tool_a, "tool_big": tool_big, "tool_small": tool_small},
        {"branch": workflow},
    )

    result = engine.start(workflow, {"x": 10})  # fake_tool doubles -> 20, >= 10 -> "big"

    assert result.type == "completed"
    assert tool_big.executed_with == [1]
    assert tool_small.executed_with == []


def test_step_retries_until_it_succeeds(db_session):
    flaky = FlakyTool(fail_times=2)
    workflow = WorkflowDefinition(
        name="retry",
        description="",
        start_step_id="a",
        steps={
            "a": WorkflowStep(
                id="a",
                tool_name="flaky_tool",
                build_args=lambda ctx: {"x": 1},
                retry_policy=RetryPolicy(max_attempts=3),
            )
        },
    )
    engine = make_engine(db_session, {"flaky_tool": flaky}, {"retry": workflow})

    result = engine.start(workflow, {})

    assert result.type == "completed"
    assert flaky.attempts == 3


def test_retry_exhausted_follows_on_failure_step(db_session):
    always_fails = AlwaysFailsTool()
    recovery = FakeTool()
    recovery.name = "recovery_tool"
    workflow = WorkflowDefinition(
        name="fail_path",
        description="",
        start_step_id="a",
        steps={
            "a": WorkflowStep(
                id="a",
                tool_name="always_fails_tool",
                build_args=lambda ctx: {"x": 1},
                retry_policy=RetryPolicy(max_attempts=2),
                on_failure="recover",
            ),
            "recover": WorkflowStep(id="recover", tool_name="recovery_tool", build_args=lambda ctx: {"x": 5}),
        },
    )
    engine = make_engine(
        db_session, {"always_fails_tool": always_fails, "recovery_tool": recovery}, {"fail_path": workflow}
    )

    result = engine.start(workflow, {})

    assert result.type == "completed"
    assert recovery.executed_with == [5]


def test_failure_with_no_on_failure_marks_the_run_failed(db_session):
    always_fails = AlwaysFailsTool()
    workflow = WorkflowDefinition(
        name="dead_end",
        description="",
        start_step_id="a",
        steps={"a": WorkflowStep(id="a", tool_name="always_fails_tool", build_args=lambda ctx: {"x": 1})},
    )
    engine = make_engine(db_session, {"always_fails_tool": always_fails}, {"dead_end": workflow})

    result = engine.start(workflow, {})

    assert result.type == "failed"
    assert result.error is not None


def test_approval_gated_step_pauses_then_resumes_on_approval(db_session):
    approval_tool = ApprovalTool()
    after = FakeTool()
    after.name = "after_tool"
    workflow = WorkflowDefinition(
        name="approve_flow",
        description="",
        start_step_id="a",
        steps={
            "a": WorkflowStep(
                id="a", tool_name="approval_tool", build_args=lambda ctx: {"x": 5}, next=("b",)
            ),
            "b": WorkflowStep(
                id="b", tool_name="after_tool", build_args=lambda ctx: {"x": ctx.results["a"]["value"]}
            ),
        },
    )
    engine = make_engine(
        db_session, {"approval_tool": approval_tool, "after_tool": after}, {"approve_flow": workflow}
    )

    paused = engine.start(workflow, {})
    assert paused.type == "paused_for_approval"
    assert approval_tool.executed_with == []

    result = engine.resolve_confirmation(paused.confirmation_id, approved=True)

    assert result.type == "completed"
    assert approval_tool.executed_with == [5]
    assert after.executed_with == [5]


def test_approval_gated_step_rejected_fails_the_run(db_session):
    approval_tool = ApprovalTool()
    workflow = WorkflowDefinition(
        name="reject_flow",
        description="",
        start_step_id="a",
        steps={"a": WorkflowStep(id="a", tool_name="approval_tool", build_args=lambda ctx: {"x": 5})},
    )
    engine = make_engine(db_session, {"approval_tool": approval_tool}, {"reject_flow": workflow})

    paused = engine.start(workflow, {})
    result = engine.resolve_confirmation(paused.confirmation_id, approved=False)

    assert result.type == "failed"
    assert approval_tool.executed_with == []


def test_unknown_tool_name_fails_the_run(db_session):
    workflow = WorkflowDefinition(
        name="bad_tool",
        description="",
        start_step_id="a",
        steps={"a": WorkflowStep(id="a", tool_name="does_not_exist", build_args=lambda ctx: {})},
    )
    engine = make_engine(db_session, {}, {"bad_tool": workflow})

    result = engine.start(workflow, {})

    assert result.type == "failed"
    assert "does_not_exist" in result.error


def test_step_result_with_non_json_native_fields_persists_correctly(db_session):
    # A tool result containing a datetime (or similar non-JSON-native type) must
    # survive being stored in WorkflowRun.context, a real JSON column -- a plain
    # BaseModel.model_dump() keeps native Python types and fails to serialize.
    tool = DatetimeTool()
    workflow = WorkflowDefinition(
        name="datetime_flow",
        description="",
        start_step_id="a",
        steps={"a": WorkflowStep(id="a", tool_name="datetime_tool", build_args=lambda ctx: {"x": 1})},
    )
    engine = make_engine(db_session, {"datetime_tool": tool}, {"datetime_flow": workflow})

    result = engine.start(workflow, {})

    assert result.type == "completed"


def test_resolving_an_already_resolved_confirmation_is_a_no_op(db_session):
    approval_tool = ApprovalTool()
    workflow = WorkflowDefinition(
        name="already",
        description="",
        start_step_id="a",
        steps={"a": WorkflowStep(id="a", tool_name="approval_tool", build_args=lambda ctx: {"x": 5})},
    )
    engine = make_engine(db_session, {"approval_tool": approval_tool}, {"already": workflow})
    paused = engine.start(workflow, {})
    engine.resolve_confirmation(paused.confirmation_id, approved=True)

    result = engine.resolve_confirmation(paused.confirmation_id, approved=True)

    assert result.content == "That confirmation was already resolved."
    assert approval_tool.executed_with == [5]
