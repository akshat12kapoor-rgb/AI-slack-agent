import json
from dataclasses import dataclass
from typing import Literal

import structlog

from app.agent.prompts import build_system_prompt
from app.config.settings import get_settings
from app.llm.base import LLMClient
from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.tools.base import Tool
from app.tools.execution import execute_tool
from app.tools.registry import ToolRegistry
from app.tools.routing.base import RoutingQuery, ToolRouter
from app.tools.routing.keyword_router import KeywordToolRouter

logger = structlog.get_logger(__name__)

MAX_TOOL_ITERATIONS = 5


@dataclass
class AgentTurnResult:
    type: Literal["message", "confirmation_required"]
    content: str | None = None
    confirmation_id: str | None = None
    tool_name: str | None = None
    tool_args: dict | None = None
    summary: str | None = None


class CoreAgent:
    """Owns intent -> tool decision -> execution -> response. Knows tools exist and
    that some require approval; knows nothing about what any specific tool does
    (e.g. calendars, email) — that knowledge lives entirely in the Tool implementations.
    """

    def __init__(
        self,
        llm: LLMClient,
        tool_registry: ToolRegistry,
        conversation_store: ConversationStore,
        confirmation_store: ConfirmationStore,
        tool_router: ToolRouter | None = None,
    ):
        self._llm = llm
        self._tools = tool_registry
        self._conversations = conversation_store
        self._confirmations = confirmation_store
        self._router = tool_router or KeywordToolRouter()
        self._router.warm(self._tools.all())

    def handle_message(self, conversation_id: str, user_message: str) -> AgentTurnResult:
        self._conversations.append_message(conversation_id, "user", user_message)
        history = self._conversations.get_history(conversation_id)
        messages = [{"role": "system", "content": build_system_prompt()}, *history]

        result = self._run_tool_loop(conversation_id, messages, user_message)
        if result.type == "message":
            self._conversations.append_message(conversation_id, "assistant", result.content or "")
        return result

    def resolve_confirmation(self, confirmation_id: str, approved: bool) -> AgentTurnResult:
        confirmation = self._confirmations.get(confirmation_id)
        if confirmation is None:
            return AgentTurnResult(type="message", content="That confirmation no longer exists.")
        if confirmation.status != "pending":
            return AgentTurnResult(
                type="message", content="That confirmation was already resolved."
            )

        self._confirmations.resolve(confirmation_id, approved)
        tool = self._tools.get(confirmation.tool_name)

        if approved and tool is not None:
            tool_result_content = self._execute_tool(tool, confirmation.tool_args)
        else:
            tool_result_content = json.dumps(
                {"cancelled": True, "reason": "User did not approve this action."}
            )

        self._conversations.append_tool_call(
            confirmation.conversation_id,
            confirmation.tool_call_id,
            confirmation.tool_name,
            confirmation.tool_args,
            confirmation.provider_metadata,
        )
        self._conversations.append_tool_result(
            confirmation.conversation_id, confirmation.tool_call_id, confirmation.tool_name, tool_result_content
        )

        messages = [
            {"role": "system", "content": build_system_prompt()},
            *self._conversations.get_history(confirmation.conversation_id),
        ]
        response = self._llm.chat(messages)
        content = response.content or "Done."
        self._conversations.append_message(confirmation.conversation_id, "assistant", content)
        return AgentTurnResult(type="message", content=content)

    def _run_tool_loop(self, conversation_id: str, messages: list[dict], user_query: str) -> AgentTurnResult:
        for _ in range(MAX_TOOL_ITERATIONS):
            # Re-selected every iteration (not once per turn) so a multi-step turn
            # isn't stuck with only the first iteration's guess at relevant tools.
            response = self._llm.chat(messages, tools=self._select_tool_schemas(user_query))

            if not response.tool_calls:
                return AgentTurnResult(type="message", content=response.content or "")

            call = response.tool_calls[0]
            tool = self._tools.get(call.name)

            if tool is None:
                logger.warning("unknown_tool_requested", tool_name=call.name)
                # OpenAI-compatible backends (Groq, Gemini) reject a tool-role message
                # that isn't preceded by a matching assistant tool_calls entry with the
                # same id -- so this must mirror the real-tool branch's message shape
                # below, not just append the tool result on its own.
                unknown_tool_call: dict = {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments},
                }
                if call.provider_metadata:
                    unknown_tool_call["extra_content"] = call.provider_metadata
                messages.append({"role": "assistant", "content": "", "tool_calls": [unknown_tool_call]})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": json.dumps({"error": "unknown tool"}),
                    }
                )
                continue

            if tool.requires_approval:
                summary = self._summarize_tool_call(tool, call.arguments)
                confirmation = self._confirmations.create(
                    conversation_id, call.id, call.name, call.arguments, summary, call.provider_metadata
                )
                return AgentTurnResult(
                    type="confirmation_required",
                    confirmation_id=confirmation.id,
                    tool_name=call.name,
                    tool_args=call.arguments,
                    summary=summary,
                )

            tool_result_content = self._execute_tool(tool, call.arguments)
            self._conversations.append_tool_call(
                conversation_id, call.id, call.name, call.arguments, call.provider_metadata
            )
            self._conversations.append_tool_result(conversation_id, call.id, call.name, tool_result_content)
            assistant_tool_call: dict = {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            if call.provider_metadata:
                assistant_tool_call["extra_content"] = call.provider_metadata
            messages.append({"role": "assistant", "content": "", "tool_calls": [assistant_tool_call]})
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": tool_result_content}
            )

        logger.warning("tool_loop_exhausted", conversation_id=conversation_id)
        return AgentTurnResult(
            type="message", content="I wasn't able to finish that request — could you rephrase it?"
        )

    def _select_tool_schemas(self, query: str) -> list[dict]:
        settings = get_settings()
        all_tools = self._tools.all()
        if not settings.tool_router_enabled:
            return self._tools.get_tool_schemas()

        ranked = self._router.rank(RoutingQuery(text=query), all_tools)
        selected = [
            ranked_tool.tool for ranked_tool in ranked if ranked_tool.score >= settings.tool_router_min_score
        ][: settings.tool_router_top_n]
        if not selected:
            selected = all_tools[: settings.tool_router_top_n]
        return [tool.to_ollama_schema() for tool in selected]

    def _summarize_tool_call(self, tool: Tool, arguments: dict) -> str:
        return f"{tool.description}\nArguments: {json.dumps(arguments, default=str)}"

    def _execute_tool(self, tool: Tool, arguments: dict) -> str:
        try:
            result = execute_tool(tool, arguments)
            return result.model_dump_json()
        except Exception as exc:  # noqa: BLE001 - fed back to the LLM as tool output, not raised
            logger.error("tool_execution_failed", tool_name=tool.name, error=str(exc))
            return json.dumps({"error": str(exc)})
