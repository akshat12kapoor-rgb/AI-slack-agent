from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.tools.routing.base import RoutingQuery  # reused, not duplicated -- see docstring there
from app.workflows.base import WorkflowDefinition

__all__ = ["RoutingQuery", "RankedWorkflow", "WorkflowSelector"]


@dataclass(frozen=True)
class RankedWorkflow:
    workflow: WorkflowDefinition
    score: float


class WorkflowSelector(ABC):
    """Decides whether a conversational message matches a known
    WorkflowDefinition well enough for CoreAgent to hand the whole turn to
    WorkflowEngine instead of running its normal tool-calling loop. Pure
    Python, deterministic, no LLM calls -- structurally identical to ToolRouter
    (app/tools/routing/base.py) so a future autonomous Planner can implement
    this same interface and drop into CoreAgent's constructor without
    WorkflowEngine (or this interface) needing to change at all.
    """

    def warm(self, workflows: list[WorkflowDefinition]) -> None:
        """Optional one-time precomputation hook, mirroring ToolRouter.warm()
        (app/tools/routing/base.py). No-op by default; KeywordWorkflowSelector
        needs no precomputation.
        """
        return None

    @abstractmethod
    def select(self, query: RoutingQuery, workflows: list[WorkflowDefinition]) -> list[RankedWorkflow]:
        """Every given workflow, scored and ordered highest-first. Callers
        (CoreAgent) decide the cutoff -- selectors only rank, never choose.
        """
        raise NotImplementedError
