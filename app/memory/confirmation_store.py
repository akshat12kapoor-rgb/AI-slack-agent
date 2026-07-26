from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.memory.models import ConfirmationStatus, PendingConfirmation


class ConfirmationStore:
    """Repository for tool calls awaiting human approval."""

    def __init__(self, session: Session):
        self._session = session

    def create(
        self,
        conversation_id: str,
        tool_call_id: str,
        tool_name: str,
        tool_args: dict,
        summary: str,
        provider_metadata: dict | None = None,
        workflow_run_id: str | None = None,
    ) -> PendingConfirmation:
        confirmation = PendingConfirmation(
            conversation_id=conversation_id,
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            tool_args=tool_args,
            summary=summary,
            provider_metadata=provider_metadata,
            workflow_run_id=workflow_run_id,
        )
        self._session.add(confirmation)
        self._session.commit()
        self._session.refresh(confirmation)
        return confirmation

    def get(self, confirmation_id: str) -> PendingConfirmation | None:
        return self._session.get(PendingConfirmation, confirmation_id)

    def resolve(self, confirmation_id: str, approved: bool) -> PendingConfirmation | None:
        confirmation = self.get(confirmation_id)
        if confirmation is None:
            return None
        confirmation.status = (
            ConfirmationStatus.APPROVED.value if approved else ConfirmationStatus.REJECTED.value
        )
        confirmation.resolved_at = datetime.now(timezone.utc)
        self._session.commit()
        self._session.refresh(confirmation)
        return confirmation
