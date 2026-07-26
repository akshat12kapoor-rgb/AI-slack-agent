from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_workflow_engine, get_workflow_registry
from app.api.schemas import WorkflowConfirmRequest, WorkflowRunRequest, WorkflowRunResponse
from app.workflows.engine import WorkflowEngine, WorkflowRunResult
from app.workflows.registry import WorkflowRegistry

router = APIRouter(prefix="/workflows")


def _to_response(result: WorkflowRunResult) -> WorkflowRunResponse:
    return WorkflowRunResponse(
        type=result.type,
        run_id=result.run_id,
        step_id=result.step_id,
        content=result.content,
        confirmation_id=result.confirmation_id,
        summary=result.summary,
        error=result.error,
    )


@router.post("/{name}/run", response_model=WorkflowRunResponse)
def run_workflow(
    name: str,
    request: WorkflowRunRequest,
    engine: WorkflowEngine = Depends(get_workflow_engine),
    workflow_registry: WorkflowRegistry = Depends(get_workflow_registry),
) -> WorkflowRunResponse:
    workflow = workflow_registry.get(name)
    if workflow is None:
        raise HTTPException(status_code=404, detail=f"No workflow named {name!r}")
    result = engine.start(workflow, request.initial_input, request.conversation_id)
    return _to_response(result)


@router.post("/confirm", response_model=WorkflowRunResponse)
def confirm_workflow(
    request: WorkflowConfirmRequest, engine: WorkflowEngine = Depends(get_workflow_engine)
) -> WorkflowRunResponse:
    result = engine.resolve_confirmation(request.confirmation_id, request.approved)
    return _to_response(result)
