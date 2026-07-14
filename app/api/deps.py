from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session

from app.agent.core_agent import CoreAgent
from app.config.settings import get_settings
from app.llm.ollama_client import OllamaClient
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.memory.db import get_session
from app.tools.registry import ToolRegistry


@lru_cache
def get_tool_registry() -> ToolRegistry:
    return ToolRegistry().discover()


@lru_cache
def get_llm_client() -> OllamaClient:
    settings = get_settings()
    return OllamaClient(
        host=settings.ollama_host, model=settings.ollama_model, timeout=settings.ollama_timeout_seconds
    )


def get_core_agent(session: Session = Depends(get_session)) -> CoreAgent:
    return CoreAgent(
        llm=get_llm_client(),
        tool_registry=get_tool_registry(),
        conversation_store=ConversationStore(session),
        confirmation_store=ConfirmationStore(session),
    )
