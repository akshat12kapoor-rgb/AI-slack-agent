from fastapi import APIRouter, Depends

from app.agent.core_agent import AgentTurnResult, CoreAgent
from app.api.deps import get_core_agent
from app.api.schemas import ChatRequest, ChatResponse, ConfirmRequest

router = APIRouter()


def _to_response(result: AgentTurnResult) -> ChatResponse:
    return ChatResponse(
        type=result.type,
        content=result.content,
        confirmation_id=result.confirmation_id,
        tool_name=result.tool_name,
        tool_args=result.tool_args,
        summary=result.summary,
    )


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, agent: CoreAgent = Depends(get_core_agent)) -> ChatResponse:
    result = agent.handle_message(request.conversation_id, request.message)
    return _to_response(result)


@router.post("/chat/confirm", response_model=ChatResponse)
def confirm(request: ConfirmRequest, agent: CoreAgent = Depends(get_core_agent)) -> ChatResponse:
    result = agent.resolve_confirmation(request.confirmation_id, request.approved)
    return _to_response(result)
