from types import SimpleNamespace
from unittest.mock import patch

from app.agent.core_agent import CoreAgent
from app.llm.base import LLMResponse, ToolCall
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.tools.routing.base import RankedTool
from app.workflows.base import WorkflowDefinition, WorkflowStep
from app.workflows.engine import WorkflowRunResult
from app.workflows.routing.base import RankedWorkflow
from tests.fakes import (
    ApprovalTool,
    FakeLLMClient,
    FakeRegistry,
    FakeTool,
    FakeToolRouter,
    FakeWorkflowEngine,
    FakeWorkflowRegistry,
    FakeWorkflowSelector,
)


def make_agent(
    db_session,
    llm,
    tools,
    tool_router=None,
    workflow_engine=None,
    workflow_registry=None,
    workflow_selector=None,
):
    return CoreAgent(
        llm=llm,
        tool_registry=FakeRegistry(tools),
        conversation_store=ConversationStore(db_session),
        confirmation_store=ConfirmationStore(db_session),
        tool_router=tool_router,
        workflow_engine=workflow_engine,
        workflow_registry=workflow_registry,
        workflow_selector=workflow_selector,
    )


def _router_settings(**overrides):
    defaults = {
        "tool_router_enabled": True,
        "tool_router_top_n": 10,
        "tool_router_min_score": 0.0,
        "workflow_selector_enabled": True,
        "workflow_selector_min_score": 0.2,
        "conversation_history_max_tokens": 3000,
        # The tool loop reads the active provider on every iteration to check it
        # against its quota. fallback_llm_provider is deliberately the same
        # provider, which makes _fallback_llm() return None: these tests are
        # about routing and history windowing, and a stub that could swap the
        # client mid-loop would be testing failover by accident.
        "llm_provider": "gemini",
        "fallback_llm_provider": "gemini",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _workflow(name: str) -> WorkflowDefinition:
    return WorkflowDefinition(
        name=name,
        description="",
        start_step_id="a",
        steps={"a": WorkflowStep(id="a", tool_name="anything", build_args=lambda ctx: {})},
        keywords=frozenset({name}),
    )


def test_returns_plain_message_when_no_tool_call(db_session):
    llm = FakeLLMClient([LLMResponse(content="Hello there")])
    agent = make_agent(db_session, llm, {})

    result = agent.handle_message("conv-1", "hi")

    assert result.type == "message"
    assert result.content == "Hello there"
    history = ConversationStore(db_session).get_history("conv-1")
    assert [m["role"] for m in history] == ["user", "assistant"]


def test_executes_non_approval_tool_then_returns_final_message(db_session):
    tool = FakeTool()
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(name="fake_tool", arguments={"x": 3})]),
            LLMResponse(content="Result is 6"),
        ]
    )
    agent = make_agent(db_session, llm, {"fake_tool": tool})

    result = agent.handle_message("conv-2", "double 3")

    assert result.type == "message"
    assert result.content == "Result is 6"
    assert tool.executed_with == [3]
    assert len(llm.calls) == 2


def test_pauses_for_approval_required_tool(db_session):
    tool = ApprovalTool()
    llm = FakeLLMClient(
        [LLMResponse(content=None, tool_calls=[ToolCall(name="approval_tool", arguments={"x": 5})])]
    )
    agent = make_agent(db_session, llm, {"approval_tool": tool})

    result = agent.handle_message("conv-3", "do the risky thing")

    assert result.type == "confirmation_required"
    assert result.tool_name == "approval_tool"
    assert result.tool_args == {"x": 5}
    assert tool.executed_with == []


def test_resolve_confirmation_approved_executes_tool(db_session):
    tool = ApprovalTool()
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(name="approval_tool", arguments={"x": 5})]),
            LLMResponse(content="Done, value is 5"),
        ]
    )
    agent = make_agent(db_session, llm, {"approval_tool": tool})
    pending = agent.handle_message("conv-4", "do the risky thing")

    result = agent.resolve_confirmation(pending.confirmation_id, approved=True)

    assert tool.executed_with == [5]
    assert result.type == "message"
    assert result.content == "Done, value is 5"


def test_resolve_confirmation_rejected_does_not_execute_tool(db_session):
    tool = ApprovalTool()
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(name="approval_tool", arguments={"x": 5})]),
            LLMResponse(content="Okay, cancelled."),
        ]
    )
    agent = make_agent(db_session, llm, {"approval_tool": tool})
    pending = agent.handle_message("conv-5", "do the risky thing")

    result = agent.resolve_confirmation(pending.confirmation_id, approved=False)

    assert tool.executed_with == []
    assert result.type == "message"
    assert result.content == "Okay, cancelled."


def test_non_approval_tool_call_persists_matching_tool_call_id(db_session):
    # OpenAI-compatible backends (Groq, Gemini) reject a tool-role message whose
    # tool_call_id doesn't match the assistant's original tool_calls entry -- the
    # persisted history must carry the same id on both sides for this to work.
    tool = FakeTool()
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(id="call-1", name="fake_tool", arguments={"x": 3})]),
            LLMResponse(content="Result is 6"),
        ]
    )
    agent = make_agent(db_session, llm, {"fake_tool": tool})

    agent.handle_message("conv-6", "double 3")

    history = ConversationStore(db_session).get_history("conv-6")
    assistant_call = next(m for m in history if m.get("tool_calls"))
    tool_result = next(m for m in history if m["role"] == "tool")
    assert assistant_call["tool_calls"][0]["id"] == "call-1"
    assert tool_result["tool_call_id"] == "call-1"


def test_resolve_confirmation_persists_the_original_tool_call_id(db_session):
    tool = ApprovalTool()
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(id="call-2", name="approval_tool", arguments={"x": 5})]),
            LLMResponse(content="Done, value is 5"),
        ]
    )
    agent = make_agent(db_session, llm, {"approval_tool": tool})
    pending = agent.handle_message("conv-7", "do the risky thing")

    agent.resolve_confirmation(pending.confirmation_id, approved=True)

    history = ConversationStore(db_session).get_history("conv-7")
    assistant_call = next(m for m in history if m.get("tool_calls"))
    tool_result = next(m for m in history if m["role"] == "tool")
    assert assistant_call["tool_calls"][0]["id"] == "call-2"
    assert tool_result["tool_call_id"] == "call-2"


def test_non_approval_tool_call_persists_provider_metadata(db_session):
    # Gemini's "thinking" models require their thought_signature blob echoed back
    # verbatim on a later turn -- must survive the round trip through storage.
    tool = FakeTool()
    llm = FakeLLMClient(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="call-3",
                        name="fake_tool",
                        arguments={"x": 3},
                        provider_metadata={"google": {"thought_signature": "abc"}},
                    )
                ],
            ),
            LLMResponse(content="Result is 6"),
        ]
    )
    agent = make_agent(db_session, llm, {"fake_tool": tool})

    agent.handle_message("conv-8", "double 3")

    history = ConversationStore(db_session).get_history("conv-8")
    assistant_call = next(m for m in history if m.get("tool_calls"))
    assert assistant_call["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "abc"}}


def test_resolve_confirmation_persists_provider_metadata(db_session):
    tool = ApprovalTool()
    llm = FakeLLMClient(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="call-4",
                        name="approval_tool",
                        arguments={"x": 5},
                        provider_metadata={"google": {"thought_signature": "xyz"}},
                    )
                ],
            ),
            LLMResponse(content="Done, value is 5"),
        ]
    )
    agent = make_agent(db_session, llm, {"approval_tool": tool})
    pending = agent.handle_message("conv-9", "do the risky thing")

    agent.resolve_confirmation(pending.confirmation_id, approved=True)

    history = ConversationStore(db_session).get_history("conv-9")
    assistant_call = next(m for m in history if m.get("tool_calls"))
    assert assistant_call["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "xyz"}}


def test_only_top_ranked_tool_schemas_are_sent_to_the_llm(db_session):
    fake_tool = FakeTool()
    approval_tool = ApprovalTool()
    llm = FakeLLMClient([LLMResponse(content="done")])
    router = FakeToolRouter(
        ranking=[RankedTool(tool=fake_tool, score=0.9), RankedTool(tool=approval_tool, score=0.1)]
    )
    agent = make_agent(
        db_session, llm, {"fake_tool": fake_tool, "approval_tool": approval_tool}, tool_router=router
    )

    with patch("app.agent.core_agent.get_settings", return_value=_router_settings(tool_router_top_n=1)):
        agent.handle_message("conv-10", "hello")

    sent_tools = llm.calls[0][1]
    assert [t["function"]["name"] for t in sent_tools] == ["fake_tool"]


def test_disabling_the_router_sends_every_tool_schema(db_session):
    fake_tool = FakeTool()
    approval_tool = ApprovalTool()
    llm = FakeLLMClient([LLMResponse(content="done")])
    # Ranking would normally exclude approval_tool -- disabling the router should
    # bypass it entirely and fall back to the old "send everything" behavior.
    router = FakeToolRouter(ranking=[RankedTool(tool=fake_tool, score=0.9)])
    agent = make_agent(
        db_session, llm, {"fake_tool": fake_tool, "approval_tool": approval_tool}, tool_router=router
    )

    with patch("app.agent.core_agent.get_settings", return_value=_router_settings(tool_router_enabled=False)):
        agent.handle_message("conv-11", "hello")

    sent_tools = llm.calls[0][1]
    assert {t["function"]["name"] for t in sent_tools} == {"fake_tool", "approval_tool"}


def test_falls_back_to_all_tools_when_nothing_clears_the_score_floor(db_session):
    fake_tool = FakeTool()
    llm = FakeLLMClient([LLMResponse(content="done")])
    router = FakeToolRouter(ranking=[RankedTool(tool=fake_tool, score=0.0)])
    agent = make_agent(db_session, llm, {"fake_tool": fake_tool}, tool_router=router)

    settings = _router_settings(tool_router_min_score=0.5, tool_router_top_n=5)
    with patch("app.agent.core_agent.get_settings", return_value=settings):
        agent.handle_message("conv-12", "hello")

    sent_tools = llm.calls[0][1]
    assert [t["function"]["name"] for t in sent_tools] == ["fake_tool"]


def test_tool_schemas_are_reselected_on_each_tool_loop_iteration(db_session):
    tool_a = FakeTool()
    tool_a.name = "tool_a"
    tool_b = FakeTool()
    tool_b.name = "tool_b"
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(name="tool_a", arguments={"x": 1})]),
            LLMResponse(content="done"),
        ]
    )
    # A router whose ranking differs from call to call proves the selection isn't
    # frozen once at the start of the turn.
    rankings = [
        [RankedTool(tool=tool_a, score=1.0), RankedTool(tool=tool_b, score=0.0)],
        [RankedTool(tool=tool_b, score=1.0), RankedTool(tool=tool_a, score=0.0)],
    ]

    class SequencedRouter(FakeToolRouter):
        def rank(self, query, tools):
            return rankings.pop(0)

    agent = make_agent(db_session, llm, {"tool_a": tool_a, "tool_b": tool_b}, tool_router=SequencedRouter())

    with patch("app.agent.core_agent.get_settings", return_value=_router_settings(tool_router_top_n=1)):
        agent.handle_message("conv-13", "hello")

    first_call_tools = llm.calls[0][1]
    second_call_tools = llm.calls[1][1]
    assert [t["function"]["name"] for t in first_call_tools] == ["tool_a"]
    assert [t["function"]["name"] for t in second_call_tools] == ["tool_b"]


def test_unknown_tool_request_still_produces_a_valid_message_sequence(db_session):
    # OpenAI-compatible backends (Groq, Gemini) reject any tool-role message that
    # isn't immediately preceded by an assistant message whose tool_calls array
    # contains a matching id -- a hallucinated/unknown tool name must not break that
    # invariant, or the *next* LLM call in the loop 400s and the whole request 500s.
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(id="call-x", name="made_up_tool", arguments={})]),
            LLMResponse(content="done"),
        ]
    )
    agent = make_agent(db_session, llm, {})

    result = agent.handle_message("conv-14", "do the thing")

    assert result.type == "message"
    assert result.content == "done"
    second_call_messages = llm.calls[1][0]
    assistant_call = next(m for m in second_call_messages if m.get("tool_calls"))
    tool_result = next(m for m in second_call_messages if m["role"] == "tool")
    assert assistant_call["tool_calls"][0]["id"] == "call-x"
    assert tool_result["tool_call_id"] == "call-x"
    assert second_call_messages.index(assistant_call) < second_call_messages.index(tool_result)


def test_matching_workflow_is_invoked_instead_of_the_tool_loop(db_session):
    workflow = _workflow("briefing")
    llm = FakeLLMClient([])
    engine = FakeWorkflowEngine([WorkflowRunResult(type="completed", run_id="run-1", content="All done.")])
    agent = make_agent(
        db_session,
        llm,
        {},
        workflow_engine=engine,
        workflow_registry=FakeWorkflowRegistry({"briefing": workflow}),
        workflow_selector=FakeWorkflowSelector(),
    )

    result = agent.handle_message("conv-w1", "give me my morning briefing")

    assert result.type == "message"
    assert result.content == "All done."
    assert len(engine.start_calls) == 1
    started_workflow, initial_input, conversation_id = engine.start_calls[0]
    assert started_workflow is workflow
    assert initial_input == {"message": "give me my morning briefing"}
    assert conversation_id == "conv-w1"
    assert llm.calls == []


def test_low_scoring_workflow_falls_through_to_the_tool_loop(db_session):
    workflow = _workflow("briefing")
    llm = FakeLLMClient([LLMResponse(content="Hi there")])
    engine = FakeWorkflowEngine([])
    selector = FakeWorkflowSelector(ranking=[RankedWorkflow(workflow=workflow, score=0.0)])
    agent = make_agent(
        db_session,
        llm,
        {},
        workflow_engine=engine,
        workflow_registry=FakeWorkflowRegistry({"briefing": workflow}),
        workflow_selector=selector,
    )

    result = agent.handle_message("conv-w2", "hello")

    assert result.type == "message"
    assert result.content == "Hi there"
    assert engine.start_calls == []


def test_workflow_selector_disabled_falls_through_to_the_tool_loop(db_session):
    workflow = _workflow("briefing")
    llm = FakeLLMClient([LLMResponse(content="Hi there")])
    engine = FakeWorkflowEngine([])
    agent = make_agent(
        db_session,
        llm,
        {},
        workflow_engine=engine,
        workflow_registry=FakeWorkflowRegistry({"briefing": workflow}),
        workflow_selector=FakeWorkflowSelector(),
    )

    with patch(
        "app.agent.core_agent.get_settings", return_value=_router_settings(workflow_selector_enabled=False)
    ):
        result = agent.handle_message("conv-w3", "give me my morning briefing")

    assert result.type == "message"
    assert result.content == "Hi there"
    assert engine.start_calls == []


def test_paused_workflow_returns_confirmation_required(db_session):
    workflow = _workflow("briefing")
    llm = FakeLLMClient([])
    engine = FakeWorkflowEngine(
        [
            WorkflowRunResult(
                type="paused_for_approval", run_id="run-2", confirmation_id="conf-1", summary="Needs approval"
            )
        ]
    )
    agent = make_agent(
        db_session,
        llm,
        {},
        workflow_engine=engine,
        workflow_registry=FakeWorkflowRegistry({"briefing": workflow}),
        workflow_selector=FakeWorkflowSelector(),
    )

    result = agent.handle_message("conv-w4", "give me my morning briefing")

    assert result.type == "confirmation_required"
    assert result.confirmation_id == "conf-1"
    assert result.summary == "Needs approval"


def test_resolve_confirmation_delegates_workflow_confirmations_to_the_engine(db_session):
    confirmations = ConfirmationStore(db_session)
    conversations = ConversationStore(db_session)
    conversations.ensure_conversation("conv-w5")
    confirmation = confirmations.create(
        "conv-w5", "call-1", "some_tool", {"x": 1}, "summary", workflow_run_id="run-3"
    )
    llm = FakeLLMClient([])
    engine = FakeWorkflowEngine([WorkflowRunResult(type="completed", run_id="run-3", content="Workflow finished.")])
    agent = make_agent(db_session, llm, {}, workflow_engine=engine)

    result = agent.resolve_confirmation(confirmation.id, approved=True)

    assert result.type == "message"
    assert result.content == "Workflow finished."
    assert engine.confirmation_calls == [(confirmation.id, True)]
    history = conversations.get_history("conv-w5")
    assert any(m["role"] == "assistant" and m["content"] == "Workflow finished." for m in history)


def test_resolve_confirmation_for_plain_tool_call_ignores_workflow_engine(db_session):
    # A CoreAgent construction site that happens to supply workflow_engine (e.g.
    # the real app) must still resolve an ordinary, non-workflow confirmation
    # (workflow_run_id is NULL) through the existing tool-confirmation path.
    tool = ApprovalTool()
    llm = FakeLLMClient(
        [
            LLMResponse(content=None, tool_calls=[ToolCall(name="approval_tool", arguments={"x": 5})]),
            LLMResponse(content="Done, value is 5"),
        ]
    )
    engine = FakeWorkflowEngine([])
    agent = make_agent(db_session, llm, {"approval_tool": tool}, workflow_engine=engine)
    pending = agent.handle_message("conv-w6", "do the risky thing")

    result = agent.resolve_confirmation(pending.confirmation_id, approved=True)

    assert tool.executed_with == [5]
    assert result.content == "Done, value is 5"
    assert engine.confirmation_calls == []


def test_long_history_is_windowed_before_being_sent_to_the_llm(db_session):
    # The measured bottleneck: CoreAgent re-sends history on every LLM call, so
    # an unbounded thread multiplies straight into the provider's TPM limit.
    conversations = ConversationStore(db_session)
    for i in range(40):
        conversations.append_message("conv-window", "user", f"question {i} " + "x" * 400)
        conversations.append_message("conv-window", "assistant", f"answer {i} " + "y" * 400)

    llm = FakeLLMClient([LLMResponse(content="ok")])
    agent = make_agent(db_session, llm, {})

    with patch("app.agent.core_agent.get_settings", return_value=_router_settings()):
        agent.handle_message("conv-window", "one more question")

    sent_messages = llm.calls[0][0]
    stored = conversations.get_history("conv-window")
    assert len(sent_messages) < len(stored)
    # The newest exchange must survive, and the system prompt is always first.
    assert sent_messages[0]["role"] == "system"
    assert sent_messages[-1]["content"] == "one more question"


def test_windowing_never_orphans_a_tool_result_in_what_is_sent(db_session):
    conversations = ConversationStore(db_session)
    for i in range(30):
        conversations.append_message("conv-pairs", "user", f"q{i} " + "x" * 300)
        conversations.append_tool_call("conv-pairs", f"call-{i}", "fake_tool", {"x": i})
        conversations.append_tool_result("conv-pairs", f"call-{i}", "fake_tool", "r" * 300)
        conversations.append_message("conv-pairs", "assistant", f"a{i}")

    llm = FakeLLMClient([LLMResponse(content="ok")])
    agent = make_agent(db_session, llm, {})

    with patch("app.agent.core_agent.get_settings", return_value=_router_settings()):
        agent.handle_message("conv-pairs", "next")

    seen = set()
    for message in llm.calls[0][0]:
        for call in message.get("tool_calls") or []:
            seen.add(call["id"])
        if message.get("role") == "tool":
            assert message["tool_call_id"] in seen


def test_full_history_is_still_persisted_even_when_windowed(db_session):
    conversations = ConversationStore(db_session)
    for i in range(40):
        conversations.append_message("conv-persist", "user", f"q{i} " + "x" * 400)
        conversations.append_message("conv-persist", "assistant", f"a{i} " + "y" * 400)

    llm = FakeLLMClient([LLMResponse(content="ok")])
    agent = make_agent(db_session, llm, {})

    with patch("app.agent.core_agent.get_settings", return_value=_router_settings()):
        agent.handle_message("conv-persist", "next")

    # Windowing affects only what is sent; the store remains the full record.
    assert len(conversations.get_history("conv-persist")) == 82
