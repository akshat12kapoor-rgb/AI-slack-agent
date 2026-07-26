import pytest

from app.workflows.base import RetryPolicy, WorkflowContext, WorkflowDefinition, WorkflowStep


def _step(id: str, **overrides) -> WorkflowStep:
    defaults = {"tool_name": "fake_tool", "build_args": lambda ctx: {}}
    defaults.update(overrides)
    return WorkflowStep(id=id, **defaults)


def test_workflow_context_defaults_to_empty_results():
    ctx = WorkflowContext(initial_input={"x": 1})
    assert ctx.results == {}


def test_retry_policy_defaults_to_no_retry():
    policy = RetryPolicy()
    assert policy.max_attempts == 1
    assert policy.backoff_seconds == 0.0


def test_workflow_definition_accepts_a_valid_graph():
    definition = WorkflowDefinition(
        name="demo",
        description="A demo workflow.",
        start_step_id="a",
        steps={"a": _step("a", next=("b",)), "b": _step("b")},
    )
    assert definition.start_step_id == "a"


def test_workflow_definition_rejects_unknown_start_step():
    with pytest.raises(ValueError, match="start_step_id"):
        WorkflowDefinition(name="demo", description="", start_step_id="missing", steps={"a": _step("a")})


def test_workflow_definition_rejects_unknown_next_reference():
    with pytest.raises(ValueError, match="unknown step"):
        WorkflowDefinition(
            name="demo",
            description="",
            start_step_id="a",
            steps={"a": _step("a", next=("missing",))},
        )


def test_workflow_definition_rejects_unknown_on_failure_reference():
    with pytest.raises(ValueError, match="unknown step"):
        WorkflowDefinition(
            name="demo",
            description="",
            start_step_id="a",
            steps={"a": _step("a", on_failure="missing")},
        )
