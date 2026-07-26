import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_workflow_engine, get_workflow_registry
from app.main import app
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.memory.db import init_db
from app.workflows.base import WorkflowDefinition, WorkflowStep
from app.workflows.engine import WorkflowEngine
from app.workflows.runs import WorkflowRunStore
from tests.fakes import ApprovalTool, FakeRegistry, FakeTool, FakeWorkflowRegistry


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    init_db(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _override_workflow_engine(session_factory, tools, workflows):
    def _get_engine():
        session = session_factory()
        return WorkflowEngine(
            tool_registry=FakeRegistry(tools),
            workflow_registry=FakeWorkflowRegistry(workflows),
            workflow_run_store=WorkflowRunStore(session),
            confirmation_store=ConfirmationStore(session),
            conversation_store=ConversationStore(session),
        )

    return _get_engine


def _override_workflow_registry(workflows):
    return lambda: FakeWorkflowRegistry(workflows)


def _apply_overrides(session_factory, tools, workflows):
    app.dependency_overrides[get_workflow_engine] = _override_workflow_engine(session_factory, tools, workflows)
    app.dependency_overrides[get_workflow_registry] = _override_workflow_registry(workflows)


def _clear_overrides():
    app.dependency_overrides.pop(get_workflow_engine, None)
    app.dependency_overrides.pop(get_workflow_registry, None)


def test_run_workflow_completes_and_returns_result(session_factory):
    tool = FakeTool()
    workflow = WorkflowDefinition(
        name="demo",
        description="",
        start_step_id="a",
        steps={
            "a": WorkflowStep(
                id="a", tool_name="fake_tool", build_args=lambda ctx: {"x": ctx.initial_input["x"]}
            )
        },
    )
    _apply_overrides(session_factory, {"fake_tool": tool}, {"demo": workflow})
    try:
        with TestClient(app) as client:
            response = client.post("/workflows/demo/run", json={"initial_input": {"x": 3}})
    finally:
        _clear_overrides()

    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "completed"
    assert tool.executed_with == [3]


def test_run_unknown_workflow_returns_404(session_factory):
    _apply_overrides(session_factory, {}, {})
    try:
        with TestClient(app) as client:
            response = client.post("/workflows/does-not-exist/run", json={})
    finally:
        _clear_overrides()

    assert response.status_code == 404


def test_run_and_confirm_approval_gated_workflow(session_factory):
    approval_tool = ApprovalTool()
    workflow = WorkflowDefinition(
        name="approve",
        description="",
        start_step_id="a",
        steps={"a": WorkflowStep(id="a", tool_name="approval_tool", build_args=lambda ctx: {"x": 5})},
    )
    _apply_overrides(session_factory, {"approval_tool": approval_tool}, {"approve": workflow})
    try:
        with TestClient(app) as client:
            run_response = client.post("/workflows/approve/run", json={})
            assert run_response.status_code == 200
            run_data = run_response.json()
            assert run_data["type"] == "paused_for_approval"
            assert approval_tool.executed_with == []

            confirm_response = client.post(
                "/workflows/confirm",
                json={"confirmation_id": run_data["confirmation_id"], "approved": True},
            )
    finally:
        _clear_overrides()

    assert confirm_response.status_code == 200
    assert confirm_response.json()["type"] == "completed"
    assert approval_tool.executed_with == [5]
