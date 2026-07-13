from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent.core_agent import CoreAgent
from app.api.deps import get_core_agent
from app.llm.base import LLMResponse, ToolCall
from app.main import app
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.memory.db import init_db
from app.tools.calendar.providers.mock_provider import MockCalendarProvider
from app.tools.registry import ToolRegistry
from tests.fakes import FakeLLMClient

CALENDAR_TOOL_NAMES = {"list_events", "create_event", "update_event", "delete_event"}


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    init_db(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def isolated_calendar_registry():
    """Real ToolRegistry wired to a fresh MockCalendarProvider, so this test doesn't
    share state with other tests through the module-level provider singleton."""
    registry = ToolRegistry().discover()
    provider = MockCalendarProvider()
    for tool in registry.all():
        if tool.name in CALENDAR_TOOL_NAMES:
            tool._provider = provider
    return registry, provider


def _override_core_agent(session_factory, tool_registry, llm):
    def _get_core_agent():
        session = session_factory()
        return CoreAgent(
            llm=llm,
            tool_registry=tool_registry,
            conversation_store=ConversationStore(session),
            confirmation_store=ConfirmationStore(session),
        )

    return _get_core_agent


def test_list_events_does_not_require_approval(session_factory, isolated_calendar_registry):
    registry, _provider = isolated_calendar_registry
    now = datetime.now(timezone.utc)
    llm = FakeLLMClient(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        name="list_events",
                        arguments={
                            "start": now.isoformat(),
                            "end": (now + timedelta(days=1)).isoformat(),
                        },
                    )
                ],
            ),
            LLMResponse(content="You have a couple of events today."),
        ]
    )

    app.dependency_overrides[get_core_agent] = _override_core_agent(session_factory, registry, llm)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/chat",
                json={"conversation_id": "conv-int-1", "message": "what's on my calendar today?"},
            )
    finally:
        app.dependency_overrides.pop(get_core_agent, None)

    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "message"
    assert data["content"] == "You have a couple of events today."


def test_delete_event_requires_approval_and_removes_it(session_factory, isolated_calendar_registry):
    registry, provider = isolated_calendar_registry
    now = datetime.now(timezone.utc)
    target_event = provider.list_events(now - timedelta(days=1), now + timedelta(days=3))[0]

    llm = FakeLLMClient(
        [
            LLMResponse(
                content=None,
                tool_calls=[ToolCall(name="delete_event", arguments={"event_id": target_event.id})],
            ),
            LLMResponse(content="I've deleted that event."),
        ]
    )

    app.dependency_overrides[get_core_agent] = _override_core_agent(session_factory, registry, llm)
    try:
        with TestClient(app) as client:
            chat_response = client.post(
                "/chat", json={"conversation_id": "conv-int-2", "message": "delete my next meeting"}
            )
            assert chat_response.status_code == 200
            chat_data = chat_response.json()
            assert chat_data["type"] == "confirmation_required"

            confirm_response = client.post(
                "/chat/confirm",
                json={"confirmation_id": chat_data["confirmation_id"], "approved": True},
            )
    finally:
        app.dependency_overrides.pop(get_core_agent, None)

    assert confirm_response.status_code == 200
    confirm_data = confirm_response.json()
    assert confirm_data["type"] == "message"
    assert confirm_data["content"] == "I've deleted that event."

    remaining_ids = {
        e.id for e in provider.list_events(now - timedelta(days=1), now + timedelta(days=3))
    }
    assert target_event.id not in remaining_ids


def test_rejecting_confirmation_leaves_event_untouched(session_factory, isolated_calendar_registry):
    registry, provider = isolated_calendar_registry
    now = datetime.now(timezone.utc)
    target_event = provider.list_events(now - timedelta(days=1), now + timedelta(days=3))[0]

    llm = FakeLLMClient(
        [
            LLMResponse(
                content=None,
                tool_calls=[ToolCall(name="delete_event", arguments={"event_id": target_event.id})],
            ),
            LLMResponse(content="Okay, I left it alone."),
        ]
    )

    app.dependency_overrides[get_core_agent] = _override_core_agent(session_factory, registry, llm)
    try:
        with TestClient(app) as client:
            chat_response = client.post(
                "/chat", json={"conversation_id": "conv-int-3", "message": "delete my next meeting"}
            )
            confirmation_id = chat_response.json()["confirmation_id"]

            confirm_response = client.post(
                "/chat/confirm", json={"confirmation_id": confirmation_id, "approved": False}
            )
    finally:
        app.dependency_overrides.pop(get_core_agent, None)

    assert confirm_response.json()["content"] == "Okay, I left it alone."
    remaining_ids = {
        e.id for e in provider.list_events(now - timedelta(days=1), now + timedelta(days=3))
    }
    assert target_event.id in remaining_ids
