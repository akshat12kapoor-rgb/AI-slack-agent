from types import SimpleNamespace
from unittest.mock import patch

from app.agent.core_agent import CoreAgent
from app.llm.base import LLMResponse, ToolCall
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.tools.routing.base import RankedTool
from tests.fakes import ApprovalTool, FakeLLMClient, FakeRegistry, FakeTool, FakeToolRouter


def make_agent(db_session, llm, tools, tool_router=None):
    return CoreAgent(
        llm=llm,
        tool_registry=FakeRegistry(tools),
        conversation_store=ConversationStore(db_session),
        confirmation_store=ConfirmationStore(db_session),
        tool_router=tool_router,
    )


def _router_settings(**overrides):
    defaults = {"tool_router_enabled": True, "tool_router_top_n": 10, "tool_router_min_score": 0.0}
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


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
