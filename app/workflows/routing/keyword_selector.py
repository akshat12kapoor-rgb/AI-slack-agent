import re

from app.workflows.base import WorkflowDefinition
from app.workflows.routing.base import RankedWorkflow, RoutingQuery, WorkflowSelector

_WORD_RE = re.compile(r"[a-z0-9']+")


class KeywordWorkflowSelector(WorkflowSelector):
    """Deterministic keyword-overlap scoring against each workflow's declared
    keywords, scaled by priority. No verb/entity tiers -- unlike
    KeywordToolRouter (app/tools/routing/keyword_router.py), WorkflowDefinition
    only declares a single keywords set, since workflows are coarse-grained
    enough that one signal tier is sufficient.
    """

    def select(self, query: RoutingQuery, workflows: list[WorkflowDefinition]) -> list[RankedWorkflow]:
        words = set(_WORD_RE.findall(query.text.lower()))

        ranked = [RankedWorkflow(workflow=wf, score=self._score(words, wf)) for wf in workflows]
        ranked.sort(key=lambda ranked_workflow: ranked_workflow.score, reverse=True)
        return ranked

    def _score(self, words: set[str], workflow: WorkflowDefinition) -> float:
        if not words:
            return 0.0

        hits = len(words & workflow.keywords)
        # Normalized by the query's own word count, same reasoning as
        # KeywordToolRouter._score (app/tools/routing/keyword_router.py).
        return (hits / len(words)) * workflow.priority
