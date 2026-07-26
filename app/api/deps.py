from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session

from app.agent.core_agent import CoreAgent
from app.config.settings import get_settings
from app.llm.base import LLMClient
from app.llm.factory import build_llm_client
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.memory.db import get_session
from app.tools.registry import ToolRegistry
from app.workflows.engine import WorkflowEngine
from app.workflows.registry import WorkflowRegistry
from app.workflows.routing.base import WorkflowSelector
from app.workflows.routing.keyword_selector import KeywordWorkflowSelector
from app.workflows.runs import WorkflowRunStore


@lru_cache
def get_tool_registry() -> ToolRegistry:
    return ToolRegistry().discover()


@lru_cache
def get_workflow_registry() -> WorkflowRegistry:
    return WorkflowRegistry().discover()


@lru_cache
def get_workflow_selector() -> WorkflowSelector:
    return KeywordWorkflowSelector()


@lru_cache
def get_llm_client() -> LLMClient:
    return build_llm_client(get_settings())


def _build_workflow_engine(session: Session) -> WorkflowEngine:
    return WorkflowEngine(
        tool_registry=get_tool_registry(),
        workflow_registry=get_workflow_registry(),
        workflow_run_store=WorkflowRunStore(session),
        confirmation_store=ConfirmationStore(session),
        conversation_store=ConversationStore(session),
    )


def get_core_agent(session: Session = Depends(get_session)) -> CoreAgent:
    return CoreAgent(
        llm=get_llm_client(),
        tool_registry=get_tool_registry(),
        conversation_store=ConversationStore(session),
        confirmation_store=ConfirmationStore(session),
        workflow_engine=_build_workflow_engine(session),
        workflow_registry=get_workflow_registry(),
        workflow_selector=get_workflow_selector(),
    )


def get_workflow_engine(session: Session = Depends(get_session)) -> WorkflowEngine:
    return _build_workflow_engine(session)
