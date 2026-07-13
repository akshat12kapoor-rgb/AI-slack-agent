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
