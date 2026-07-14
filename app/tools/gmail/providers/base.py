from abc import ABC, abstractmethod

from app.tools.gmail.schemas import DraftResult, EmailDetail, EmailSummary, SearchCriteria


class GmailProvider(ABC):
    """Backing store for Gmail data, mirroring CalendarProvider's pattern: every
    Gmail Tool resolves one of these per-account (via provider_factory.py) rather
    than talking to Gmail directly.
    """

    @abstractmethod
    def search(self, criteria: SearchCriteria) -> list[EmailSummary]:
        raise NotImplementedError

    @abstractmethod
    def get_message(self, message_id: str) -> EmailDetail | None:
        raise NotImplementedError

    @abstractmethod
    def get_headers(self, message_id: str) -> dict[str, str]:
        raise NotImplementedError

    @abstractmethod
    def archive(self, message_id: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def mark_read(self, message_id: str, read: bool) -> bool:
        raise NotImplementedError

    @abstractmethod
    def add_label(self, message_id: str, label: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def remove_label(self, message_id: str, label: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def delete(self, message_id: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def create_draft(
        self, to: str, subject: str, body: str, in_reply_to: str | None = None
    ) -> DraftResult:
        raise NotImplementedError

    @abstractmethod
    def forward(self, message_id: str, to: str, note: str | None = None) -> bool:
        raise NotImplementedError

    @abstractmethod
    def send_email(self, to: str, subject: str, body: str) -> bool:
        """Sends a standalone email (not a reply/forward of an existing message).
        Currently only used by gmail_unsubscribe's mailto: path."""
        raise NotImplementedError

    @abstractmethod
    def list_labels(self) -> list[str]:
        raise NotImplementedError
