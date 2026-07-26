from sqlalchemy.orm import Session

from app.memory.models import WorkflowRun, WorkflowRunStatus
from app.workflows.base import WorkflowContext


class WorkflowRunStore:
    """Repository for WorkflowRun rows -- same shape and conventions as
    ConfirmationStore (app/memory/confirmation_store.py)."""

    def __init__(self, session: Session):
        self._session = session

    def create(self, workflow_name: str, context: WorkflowContext, conversation_id: str) -> WorkflowRun:
        run = WorkflowRun(
            workflow_name=workflow_name,
            conversation_id=conversation_id,
            status=WorkflowRunStatus.RUNNING.value,
            context={"initial_input": context.initial_input, "results": context.results},
        )
        self._session.add(run)
        self._session.commit()
        self._session.refresh(run)
        return run

    def get(self, run_id: str) -> WorkflowRun | None:
        return self._session.get(WorkflowRun, run_id)

    def save(self, run: WorkflowRun, context: WorkflowContext, status: str, current_step_id: str | None) -> None:
        run.context = {"initial_input": context.initial_input, "results": context.results}
        run.status = status
        run.current_step_id = current_step_id
        self._session.commit()
        self._session.refresh(run)

    def context_of(self, run: WorkflowRun) -> WorkflowContext:
        return WorkflowContext(
            initial_input=run.context["initial_input"], results=dict(run.context["results"])
        )
