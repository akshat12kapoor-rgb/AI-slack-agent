from pathlib import Path

from app.workflows.base import WorkflowDefinition, WorkflowStep


def _read_args(ctx) -> dict:
    return {"path": ctx.initial_input["path"]}


def _write_args(ctx) -> dict:
    return {"path": ctx.initial_input["path"], "content": ctx.initial_input["new_content"]}


def _diff_args(ctx) -> dict:
    return {"repo_path": ctx.initial_input["repo_path"]}


def _stage_args(ctx) -> dict:
    return {"repo_path": ctx.initial_input["repo_path"], "paths": [ctx.initial_input["path"]]}


def _commit_args(ctx) -> dict:
    message = ctx.initial_input.get("commit_message") or f"Update {Path(ctx.initial_input['path']).name}"
    return {"repo_path": ctx.initial_input["repo_path"], "message": message}


# category/keywords are deliberately left at WorkflowDefinition's defaults
# ("general", empty frozenset). This workflow's initial_input needs exact
# structured parameters (a real path, real new file content, a real repo path)
# that no casual conversational message plausibly supplies -- it's not a
# genuine candidate for WorkflowSelector auto-invocation, only for direct
# invocation via POST /workflows/file_update_and_commit/run. The resulting
# workflow_missing_routing_metadata warning at import time is expected, not a
# gap to fix.
file_update_and_commit_workflow = WorkflowDefinition(
    name="file_update_and_commit",
    description=(
        "Reads a file, overwrites it with new content, shows the resulting git "
        "diff, then stages and commits the change. Requires initial_input: "
        "path, new_content, repo_path, and optionally commit_message. Each "
        "mutating step (write, stage, commit) pauses for its own approval."
    ),
    start_step_id="read",
    steps={
        "read": WorkflowStep(id="read", tool_name="read_file", build_args=_read_args, next=("write",)),
        "write": WorkflowStep(id="write", tool_name="write_file", build_args=_write_args, next=("diff",)),
        "diff": WorkflowStep(id="diff", tool_name="git_diff", build_args=_diff_args, next=("stage",)),
        "stage": WorkflowStep(id="stage", tool_name="git_stage", build_args=_stage_args, next=("commit",)),
        "commit": WorkflowStep(id="commit", tool_name="git_commit", build_args=_commit_args),
    },
)
