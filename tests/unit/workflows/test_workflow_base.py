from unittest.mock import patch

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


def test_workflow_definition_metadata_defaults():
    definition = WorkflowDefinition(name="demo", description="", start_step_id="a", steps={"a": _step("a")})
    assert definition.category == "general"
    assert definition.keywords == frozenset()
    assert definition.priority == 1.0


def test_workflow_definition_accepts_custom_metadata():
    definition = WorkflowDefinition(
        name="demo",
        description="",
        start_step_id="a",
        steps={"a": _step("a")},
        category="briefing",
        keywords=frozenset({"morning", "briefing"}),
        priority=2.0,
    )
    assert definition.category == "briefing"
    assert definition.keywords == frozenset({"morning", "briefing"})
    assert definition.priority == 2.0


def test_workflow_definition_warns_when_missing_routing_metadata():
    with patch("app.workflows.base.logger") as mock_logger:
        WorkflowDefinition(name="demo", description="", start_step_id="a", steps={"a": _step("a")})
    mock_logger.warning.assert_called_once()
    assert mock_logger.warning.call_args[0][0] == "workflow_missing_routing_metadata"


def test_workflow_definition_does_not_warn_with_keywords_set():
    with patch("app.workflows.base.logger") as mock_logger:
        WorkflowDefinition(
            name="demo",
            description="",
            start_step_id="a",
            steps={"a": _step("a")},
            keywords=frozenset({"briefing"}),
        )
    mock_logger.warning.assert_not_called()
