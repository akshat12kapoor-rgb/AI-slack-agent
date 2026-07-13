from app.agent.core_agent import CoreAgent
from app.llm.base import LLMResponse, ToolCall
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from tests.fakes import ApprovalTool, FakeLLMClient, FakeRegistry, FakeTool


def make_agent(db_session, llm, tools):
    return CoreAgent(
        llm=llm,
        tool_registry=FakeRegistry(tools),
        conversation_store=ConversationStore(db_session),
        confirmation_store=ConfirmationStore(db_session),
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
