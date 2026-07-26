import uuid
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    # Populated only for role="assistant" tool-call messages and role="tool" result
    # messages, so a later turn can see real tool outputs (e.g. event ids) instead of
    # only the human-readable summary — without this, the LLM has to guess ids for
    # entities it only ever saw described in a previous turn's prose.
    tool_calls: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Only set on role="tool" messages. OpenAI-compatible LLM backends (Groq, Gemini)
    # require every tool result to reference the id of the assistant's original
    # tool_calls entry -- Ollama's native format doesn't need this, but carrying it
    # unconditionally means the same stored history works with either.
    tool_call_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ConfirmationStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class PendingConfirmation(Base):
    __tablename__ = "pending_confirmations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    tool_call_id: Mapped[str] = mapped_column(String(64))
    tool_name: Mapped[str] = mapped_column(String(100))
    tool_args: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[str] = mapped_column(Text)
    # Same opaque per-call passthrough as Message.tool_calls[].extra_content, needed
    # so a Gemini "thinking" model's tool call still has its required
    # thought_signature when the tool result is finally persisted after approval.
    provider_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # NULL for a plain CoreAgent-issued confirmation (unchanged, existing behavior).
    # Set only when WorkflowEngine created this confirmation, so
    # WorkflowEngine.resolve_confirmation() can find the run it belongs to --
    # ConfirmationStore itself needs no logic change for this to work.
    workflow_run_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_runs.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=ConfirmationStatus.PENDING.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowRunStatus(str, Enum):
    RUNNING = "running"
    PAUSED_FOR_APPROVAL = "paused_for_approval"
    COMPLETED = "completed"
    FAILED = "failed"


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workflow_name: Mapped[str] = mapped_column(String(100))
    # Optional: set only when a run is attached to a chat conversation, so
    # WorkflowEngine can post progress/results into that same thread via the
    # existing ConversationStore. A run triggered outside any conversation (e.g. a
    # future scheduled trigger) leaves this NULL.
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=WorkflowRunStatus.RUNNING.value)
    current_step_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # WorkflowContext.initial_input + .results, serialized -- the full state needed
    # to resume this run after an approval checkpoint.
    context: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
