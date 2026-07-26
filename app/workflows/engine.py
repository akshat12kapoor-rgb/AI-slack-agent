import json
import time
import uuid
from dataclasses import dataclass
from typing import Literal

import structlog

from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.memory.models import WorkflowRun, WorkflowRunStatus
from app.tools.base import Tool
from app.tools.execution import execute_tool
from app.tools.registry import ToolRegistry
from app.workflows.base import RetryPolicy, WorkflowContext, WorkflowDefinition, WorkflowStep
from app.workflows.registry import WorkflowRegistry
from app.workflows.runs import WorkflowRunStore

logger = structlog.get_logger(__name__)


@dataclass
class WorkflowRunResult:
    type: Literal["running", "paused_for_approval", "completed", "failed"]
    run_id: str
    step_id: str | None = None
    content: str | None = None
    confirmation_id: str | None = None
    summary: str | None = None
    error: str | None = None


class WorkflowEngine:
    """Deterministic interpreter for WorkflowDefinitions -- the 'execution' half
    of the planning/execution split. Never calls an LLM to decide what happens
    next; every decision (which tool, which branch, whether to retry) was already
    made when the WorkflowDefinition was authored. Mirrors CoreAgent's own
    start/resolve_confirmation shape without touching CoreAgent itself.
    """

    def __init__(
        self,
        tool_registry: ToolRegistry,
        workflow_registry: WorkflowRegistry,
        workflow_run_store: WorkflowRunStore,
        confirmation_store: ConfirmationStore,
        conversation_store: ConversationStore,
    ):
        self._tools = tool_registry
        self._workflows = workflow_registry
        self._runs = workflow_run_store
        self._confirmations = confirmation_store
        self._conversations = conversation_store

    def start(
        self, workflow: WorkflowDefinition, initial_input: dict, conversation_id: str | None = None
    ) -> WorkflowRunResult:
        # A run with no caller-supplied conversation still needs a real
        # Conversation row -- PendingConfirmation.conversation_id is a required FK,
        # so an approval checkpoint later in the run must have somewhere valid to
        # attach to even if nobody's chatting with this run in real time.
        effective_conversation_id = conversation_id or str(uuid.uuid4())
        self._conversations.ensure_conversation(effective_conversation_id)

        context = WorkflowContext(initial_input=initial_input)
        run = self._runs.create(workflow.name, context, effective_conversation_id)
        return self._run_from(run, workflow, context, workflow.start_step_id)

    def resolve_confirmation(self, confirmation_id: str, approved: bool) -> WorkflowRunResult:
        confirmation = self._confirmations.get(confirmation_id)
        if confirmation is None or confirmation.workflow_run_id is None:
            raise ValueError(f"No workflow confirmation found for id {confirmation_id!r}")

        run = self._runs.get(confirmation.workflow_run_id)
        if confirmation.status != "pending":
            return WorkflowRunResult(
                type=run.status, run_id=run.id, content="That confirmation was already resolved."
            )

        self._confirmations.resolve(confirmation_id, approved)
        workflow = self._workflows.get(run.workflow_name)
        if workflow is None:
            raise ValueError(f"Unknown workflow {run.workflow_name!r}")
        context = self._runs.context_of(run)
        step_id = run.current_step_id

        if not approved:
            return self._fail_run(run, context, step_id, "Step was not approved by the user.")

        return self._run_from(run, workflow, context, step_id, already_approved=True)

    def _run_from(
        self,
        run: WorkflowRun,
        workflow: WorkflowDefinition,
        context: WorkflowContext,
        step_id: str,
        *,
        already_approved: bool = False,
    ) -> WorkflowRunResult:
        first = True
        while True:
            step = workflow.steps[step_id]
            tool = self._tools.get(step.tool_name)
            if tool is None:
                return self._fail_run(run, context, step_id, f"Unknown tool: {step.tool_name!r}")

            requires_approval = (
                tool.requires_approval
                if step.requires_approval_override is None
                else step.requires_approval_override
            )
            arguments = step.build_args(context)

            if requires_approval and not (first and already_approved):
                return self._pause_for_approval(run, workflow, context, step, tool, arguments)

            result = self._run_step(run, workflow, context, step, tool, arguments)
            first = False
            if result.type != "running":
                return result
            step_id = result.step_id

    def _run_step(
        self,
        run: WorkflowRun,
        workflow: WorkflowDefinition,
        context: WorkflowContext,
        step: WorkflowStep,
        tool: Tool,
        arguments: dict,
    ) -> WorkflowRunResult:
        try:
            result_dict = self._execute_with_retries(tool, arguments, step.retry_policy)
        except Exception as exc:  # noqa: BLE001 - turned into a run failure or an on_failure branch
            logger.warning("workflow_step_failed", workflow=workflow.name, step_id=step.id, error=str(exc))
            if step.on_failure is not None:
                self._runs.save(run, context, WorkflowRunStatus.RUNNING.value, step.on_failure)
                return WorkflowRunResult(type="running", run_id=run.id, step_id=step.on_failure)
            return self._fail_run(run, context, step.id, str(exc))

        context.results[step.id] = result_dict
        # v1 only ever follows a single next step, even though the data model
        # (WorkflowStep.next is a tuple) already supports naming several for a
        # future concurrent engine -- see app/workflows/base.py.
        next_step_id = self._next_step_id(step, context)

        if next_step_id is None:
            self._runs.save(run, context, WorkflowRunStatus.COMPLETED.value, step.id)
            return WorkflowRunResult(
                type="completed", run_id=run.id, step_id=step.id, content=json.dumps(result_dict)
            )

        self._runs.save(run, context, WorkflowRunStatus.RUNNING.value, next_step_id)
        return WorkflowRunResult(type="running", run_id=run.id, step_id=next_step_id)

    def _next_step_id(self, step: WorkflowStep, context: WorkflowContext) -> str | None:
        if step.condition is not None:
            override = step.condition(context)
            if override is not None:
                return override
        return step.next[0] if step.next else None

    def _execute_with_retries(self, tool: Tool, arguments: dict, retry_policy: RetryPolicy) -> dict:
        last_exc: Exception | None = None
        for attempt in range(1, retry_policy.max_attempts + 1):
            try:
                result = execute_tool(tool, arguments)
                # mode="json" so non-JSON-native fields (datetimes, etc.) come back
                # as JSON-safe primitives -- this dict gets persisted directly into
                # WorkflowRun.context, unlike CoreAgent's model_dump_json() (a
                # string) which never needs to round-trip through a JSON column.
                return result.model_dump(mode="json")
            except Exception as exc:  # noqa: BLE001 - retried per policy, then re-raised to the caller
                last_exc = exc
                logger.warning(
                    "workflow_step_attempt_failed", tool_name=tool.name, attempt=attempt, error=str(exc)
                )
                if attempt < retry_policy.max_attempts and retry_policy.backoff_seconds > 0:
                    time.sleep(retry_policy.backoff_seconds)
        assert last_exc is not None
        raise last_exc

    def _pause_for_approval(
        self,
        run: WorkflowRun,
        workflow: WorkflowDefinition,
        context: WorkflowContext,
        step: WorkflowStep,
        tool: Tool,
        arguments: dict,
    ) -> WorkflowRunResult:
        call_id = str(uuid.uuid4())
        summary = (
            f"Workflow {workflow.name!r}, step {step.id!r}: {tool.description}\n"
            f"Arguments: {json.dumps(arguments, default=str)}"
        )
        confirmation = self._confirmations.create(
            run.conversation_id,
            call_id,
            tool.name,
            arguments,
            summary,
            workflow_run_id=run.id,
        )
        self._runs.save(run, context, WorkflowRunStatus.PAUSED_FOR_APPROVAL.value, step.id)
        return WorkflowRunResult(
            type="paused_for_approval",
            run_id=run.id,
            step_id=step.id,
            confirmation_id=confirmation.id,
            summary=summary,
        )

    def _fail_run(
        self, run: WorkflowRun, context: WorkflowContext, step_id: str | None, error: str
    ) -> WorkflowRunResult:
        self._runs.save(run, context, WorkflowRunStatus.FAILED.value, step_id)
        return WorkflowRunResult(type="failed", run_id=run.id, step_id=step_id, error=error)
