from sqlalchemy import select
from sqlalchemy.orm import Session

from app.memory.models import Conversation, Message


class ConversationStore:
    """Repository for conversation turns. Tool- and Workflow-agnostic."""

    def __init__(self, session: Session):
        self._session = session

    def ensure_conversation(self, conversation_id: str) -> None:
        if self._session.get(Conversation, conversation_id) is None:
            self._session.add(Conversation(id=conversation_id))
            self._session.commit()

    def append_message(self, conversation_id: str, role: str, content: str) -> None:
        self.ensure_conversation(conversation_id)
        self._session.add(Message(conversation_id=conversation_id, role=role, content=content))
        self._session.commit()

    def append_tool_call(
        self,
        conversation_id: str,
        tool_call_id: str,
        tool_name: str,
        arguments: dict,
        provider_metadata: dict | None = None,
    ) -> None:
        self.ensure_conversation(conversation_id)
        entry = {"id": tool_call_id, "type": "function", "function": {"name": tool_name, "arguments": arguments}}
        if provider_metadata:
            # Some backends (Gemini's "thinking" models) require this opaque blob
            # to come back verbatim alongside the tool call on a later turn --
            # stored as-is in the same JSON column, round-tripped by get_history().
            entry["extra_content"] = provider_metadata
        self._session.add(
            Message(conversation_id=conversation_id, role="assistant", content="", tool_calls=[entry])
        )
        self._session.commit()

    def append_tool_result(self, conversation_id: str, tool_call_id: str, tool_name: str, content: str) -> None:
        self.ensure_conversation(conversation_id)
        self._session.add(
            Message(
                conversation_id=conversation_id,
                role="tool",
                content=content,
                tool_name=tool_name,
                tool_call_id=tool_call_id,
            )
        )
        self._session.commit()

    def get_history(self, conversation_id: str) -> list[dict]:
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
        )
        messages = self._session.execute(stmt).scalars().all()

        history: list[dict] = []
        for m in messages:
            entry: dict = {"role": m.role, "content": m.content}
            if m.tool_calls:
                entry["tool_calls"] = m.tool_calls
            if m.role == "tool" and m.tool_name:
                entry["name"] = m.tool_name
            if m.role == "tool" and m.tool_call_id:
                entry["tool_call_id"] = m.tool_call_id
            history.append(entry)
        return history
