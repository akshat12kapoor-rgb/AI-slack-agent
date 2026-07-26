from app.workflows.base import WorkflowStep
from app.workflows.base import WorkflowDefinition
from app.workflows.routing.base import RoutingQuery
from app.workflows.routing.keyword_selector import KeywordWorkflowSelector


def _workflow(name: str, **overrides) -> WorkflowDefinition:
    defaults = {
        "description": "",
        "start_step_id": "a",
        "steps": {"a": WorkflowStep(id="a", tool_name="fake_tool", build_args=lambda ctx: {})},
    }
    defaults.update(overrides)
    return WorkflowDefinition(name=name, **defaults)


def test_ranks_workflow_with_matching_keywords_above_one_without():
    briefing = _workflow("briefing", keywords=frozenset({"morning", "briefing"}))
    unrelated = _workflow("unrelated", keywords=frozenset({"invoice", "payment"}))
    selector = KeywordWorkflowSelector()

    ranked = selector.select(RoutingQuery(text="give me my morning briefing"), [unrelated, briefing])

    assert ranked[0].workflow.name == "briefing"
    assert ranked[0].score > ranked[1].score


def test_empty_query_scores_everything_zero():
    workflow = _workflow("demo", keywords=frozenset({"demo"}))
    selector = KeywordWorkflowSelector()

    ranked = selector.select(RoutingQuery(text=""), [workflow])

    assert ranked[0].score == 0.0


def test_priority_scales_the_score():
    low = _workflow("low", keywords=frozenset({"briefing"}), priority=1.0)
    high = _workflow("high", keywords=frozenset({"briefing"}), priority=2.0)
    selector = KeywordWorkflowSelector()

    ranked = selector.select(RoutingQuery(text="briefing"), [low, high])

    assert ranked[0].workflow.name == "high"
    assert ranked[0].score == ranked[1].score * 2


def test_returns_every_workflow_not_just_matches():
    matching = _workflow("matching", keywords=frozenset({"briefing"}))
    non_matching = _workflow("non_matching", keywords=frozenset({"invoice"}))
    selector = KeywordWorkflowSelector()

    ranked = selector.select(RoutingQuery(text="briefing"), [matching, non_matching])

    assert {r.workflow.name for r in ranked} == {"matching", "non_matching"}
