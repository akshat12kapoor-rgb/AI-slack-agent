from typing import Literal

from pydantic import BaseModel


class ChatRequest(BaseModel):
    conversation_id: str
    message: str


class ConfirmRequest(BaseModel):
    confirmation_id: str
    approved: bool


class ChatResponse(BaseModel):
    type: Literal["message", "confirmation_required"]
    content: str | None = None
    confirmation_id: str | None = None
    tool_name: str | None = None
    tool_args: dict | None = None
    summary: str | None = None


class WorkflowRunRequest(BaseModel):
    initial_input: dict = {}
    conversation_id: str | None = None


class WorkflowConfirmRequest(BaseModel):
    confirmation_id: str
    approved: bool


class WorkflowRunResponse(BaseModel):
    # "running" never reaches this boundary -- WorkflowEngine.start()/
    # resolve_confirmation() only ever return once a run pauses or terminates.
    type: Literal["paused_for_approval", "completed", "failed"]
    run_id: str
    step_id: str | None = None
    content: str | None = None
    confirmation_id: str | None = None
    summary: str | None = None
    error: str | None = None
