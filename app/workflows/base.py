from collections.abc import Callable
from dataclasses import dataclass, field

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class WorkflowContext:
    """Accumulated state for one workflow run. Step callables (build_args,
    condition) read and write only through this -- never through global state --
    so a run's behavior depends solely on its own initial input and prior results.
    """

    initial_input: dict
    results: dict[str, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class RetryPolicy:
    """max_attempts=1 (the default) means no retry -- retrying is an explicit,
    per-step opt-in rather than an implicit behavior every step gets for free.
    """

    max_attempts: int = 1
    backoff_seconds: float = 0.0


@dataclass(frozen=True)
class WorkflowStep:
    """One node in a WorkflowDefinition's graph. Resolves to a real Tool via
    ToolRegistry.get(tool_name) at execution time -- a workflow step is never a
    new kind of capability, just a predetermined call into an existing one.
    """

    id: str
    tool_name: str
    # Plain Python, not a templating/expression language -- same "deterministic,
    # implemented entirely in Python" philosophy as KeywordToolRouter's scoring.
    build_args: Callable[[WorkflowContext], dict]
    # Unconditional continuation(s) once this step succeeds. A tuple (not a single
    # id) so a step can name multiple successors -- unused by the sequential v1
    # engine beyond running each one in turn, but the data shape already supports
    # fan-out so a future concurrent engine doesn't need a breaking shape change.
    next: tuple[str, ...] = ()
    # Optional dynamic override: called with the context after this step succeeds;
    # if it returns a step id, execution jumps there instead of `next`. Returning
    # None falls through to `next` as normal. Keeps the common case (plain
    # sequencing) a one-line `next=(...)` with no condition at all.
    condition: Callable[[WorkflowContext], str | None] | None = None
    # Step id to jump to once retries are exhausted. None means the whole run fails.
    on_failure: str | None = None
    retry_policy: RetryPolicy = RetryPolicy()
    # None (default) defers entirely to the resolved Tool's own requires_approval
    # flag -- the same flag CoreAgent already checks. Set True only to add an
    # approval gate a normally-ungated tool doesn't have in this specific
    # workflow's context; can never be used to remove a gate the Tool declares.
    requires_approval_override: bool | None = None


@dataclass(frozen=True)
class WorkflowDefinition:
    """An immutable, developer-authored plan -- the 'planning' half of the
    engine's planning/execution split. Discovered the same way Tools are
    (WorkflowRegistry mirrors ToolRegistry): a module under app/workflows/
    defines one module-level WorkflowDefinition instance, nothing else changes.
    """

    name: str
    description: str
    start_step_id: str
    steps: dict[str, WorkflowStep]
    # Routing metadata, consumed by WorkflowSelector implementations
    # (app/workflows/routing/) to decide whether a conversational message
    # matches this workflow well enough to invoke it instead of the normal
    # tool-calling loop. Deliberately narrower than Tool's category/keywords/
    # verbs/entities/priority (app/tools/base.py): workflows are coarse-grained,
    # so a single keywords set carries the whole signal -- no verb/entity tiers.
    category: str = "general"
    keywords: frozenset[str] = frozenset()
    priority: float = 1.0

    def __post_init__(self) -> None:
        if self.start_step_id not in self.steps:
            raise ValueError(
                f"WorkflowDefinition {self.name!r}: start_step_id "
                f"{self.start_step_id!r} is not in steps"
            )
        for step in self.steps.values():
            for target in (*step.next, step.on_failure):
                if target is not None and target not in self.steps:
                    raise ValueError(
                        f"WorkflowDefinition {self.name!r}: step {step.id!r} "
                        f"references unknown step {target!r}"
                    )
        if self.category == "general" and not self.keywords:
            logger.warning(
                "workflow_missing_routing_metadata",
                workflow_name=self.name,
                hint="set category/keywords so this workflow can be found by a WorkflowSelector",
            )
