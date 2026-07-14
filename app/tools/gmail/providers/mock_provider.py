import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.tools.gmail.newsletter import is_newsletter
from app.tools.gmail.providers.base import GmailProvider
from app.tools.gmail.schemas import DraftResult, EmailDetail, EmailSummary, SearchCriteria


@dataclass
class _MockMessage:
    id: str
    thread_id: str
    sender: str
    recipient: str
    subject: str
    snippet: str
    body: str
    date: datetime
    labels: list[str]
    attachment_names: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)


def _seed_messages() -> list[_MockMessage]:
    now = datetime.now(timezone.utc)

    return [
        _MockMessage(
            id=str(uuid.uuid4()),
            thread_id=str(uuid.uuid4()),
            sender="manager@company.com",
            recipient="me@gmail.com",
            subject="Q3 planning doc — can you review by Friday?",
            snippet="Hey, could you take a look at the attached planning doc and let me know by Friday?",
            body="Hey,\n\nCould you take a look at the attached planning doc and let me know by Friday if the timeline works for your team?\n\nThanks,\nManager",
            date=now - timedelta(hours=2),
            labels=["INBOX", "UNREAD", "IMPORTANT"],
            attachment_names=["q3-planning.pdf"],
        ),
        _MockMessage(
            id=str(uuid.uuid4()),
            thread_id=str(uuid.uuid4()),
            sender="newsletter@example-tech-digest.com",
            recipient="me@gmail.com",
            subject="This Week in Tech: 5 things you missed",
            snippet="This week: a new framework, a funding round, and more.",
            body="This week in tech...\n\n1. A new framework\n2. A funding round\n3. ...",
            date=now - timedelta(hours=6),
            labels=["INBOX", "UNREAD"],
            headers={
                "List-Unsubscribe": "<https://example-tech-digest.com/unsubscribe?id=abc123>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
                "List-Id": "tech-digest.example-tech-digest.com",
            },
        ),
        _MockMessage(
            id=str(uuid.uuid4()),
            thread_id=str(uuid.uuid4()),
            sender="billing@cloudhost.com",
            recipient="me@gmail.com",
            subject="Your invoice for July is ready",
            snippet="Your invoice for $42.00 is now available. Payment due by Aug 1.",
            body="Your invoice for $42.00 is now available.\n\nPayment due by Aug 1.\n\nThanks for being a customer.",
            date=now - timedelta(days=1),
            labels=["INBOX", "UNREAD"],
            attachment_names=["invoice-july.pdf"],
        ),
        _MockMessage(
            id=str(uuid.uuid4()),
            thread_id=str(uuid.uuid4()),
            sender="airline@flights.com",
            recipient="me@gmail.com",
            subject="Your booking confirmation — flight to SFO",
            snippet="Your flight itinerary and boarding pass are attached. Confirmation #XJ4K9P.",
            body="Your flight itinerary and boarding pass are attached.\n\nConfirmation #XJ4K9P\nDeparture: 10:15 AM",
            date=now - timedelta(days=2),
            labels=["INBOX"],
            attachment_names=["boarding-pass.pdf"],
        ),
        _MockMessage(
            id=str(uuid.uuid4()),
            thread_id=str(uuid.uuid4()),
            sender="me@gmail.com",
            recipient="client@partner.com",
            subject="Following up on our proposal",
            snippet="Just checking in on the proposal I sent last week — let me know your thoughts.",
            body="Hi,\n\nJust checking in on the proposal I sent last week. Let me know your thoughts whenever you get a chance.\n\nBest,\nMe",
            date=now - timedelta(days=5),
            labels=["SENT"],
        ),
    ]


class MockGmailProvider(GmailProvider):
    """In-memory Gmail inbox seeded with varied fake messages (an actionable
    request, a newsletter, an invoice, a travel confirmation, and a sent message
    awaiting reply). Good enough to build and exercise every Gmail Tool before
    real OAuth credentials/scopes exist for an account."""

    def __init__(self, initial_messages: list[_MockMessage] | None = None):
        self._messages: dict[str, _MockMessage] = {
            m.id: m for m in (initial_messages if initial_messages is not None else _seed_messages())
        }
        self._drafts: dict[str, DraftResult] = {}
        self.sent: list[dict] = []

    def _to_summary(self, msg: _MockMessage) -> EmailSummary:
        return EmailSummary(
            id=msg.id,
            thread_id=msg.thread_id,
            sender=msg.sender,
            subject=msg.subject,
            snippet=msg.snippet,
            date=msg.date,
            labels=list(msg.labels),
            unread="UNREAD" in msg.labels,
            has_attachments=bool(msg.attachment_names),
            attachment_names=list(msg.attachment_names),
        )

    def search(self, criteria: SearchCriteria) -> list[EmailSummary]:
        results = []
        for msg in self._messages.values():
            if criteria.sender and criteria.sender.lower() not in msg.sender.lower():
                continue
            if criteria.recipient and criteria.recipient.lower() not in msg.recipient.lower():
                continue
            if criteria.label and criteria.label not in msg.labels:
                continue
            if criteria.unread is not None and ("UNREAD" in msg.labels) != criteria.unread:
                continue
            if criteria.date_from and msg.date < criteria.date_from:
                continue
            if criteria.date_to and msg.date > criteria.date_to:
                continue
            if criteria.has_attachment is not None and bool(msg.attachment_names) != criteria.has_attachment:
                continue
            if criteria.important is not None and ("IMPORTANT" in msg.labels) != criteria.important:
                continue
            if criteria.newsletters_only and not is_newsletter(msg.headers):
                continue
            if criteria.query:
                haystack = f"{msg.subject} {msg.snippet} {msg.body}".lower()
                if criteria.query.lower() not in haystack:
                    continue
            results.append(msg)

        results.sort(key=lambda m: m.date, reverse=True)
        return [self._to_summary(m) for m in results[: criteria.max_results]]

    def get_message(self, message_id: str) -> EmailDetail | None:
        msg = self._messages.get(message_id)
        if msg is None:
            return None
        return EmailDetail(**self._to_summary(msg).model_dump(), body=msg.body)

    def get_headers(self, message_id: str) -> dict[str, str]:
        msg = self._messages.get(message_id)
        return dict(msg.headers) if msg else {}

    def archive(self, message_id: str) -> bool:
        msg = self._messages.get(message_id)
        if msg is None:
            return False
        if "INBOX" in msg.labels:
            msg.labels.remove("INBOX")
        return True

    def mark_read(self, message_id: str, read: bool) -> bool:
        msg = self._messages.get(message_id)
        if msg is None:
            return False
        if read and "UNREAD" in msg.labels:
            msg.labels.remove("UNREAD")
        elif not read and "UNREAD" not in msg.labels:
            msg.labels.append("UNREAD")
        return True

    def add_label(self, message_id: str, label: str) -> bool:
        msg = self._messages.get(message_id)
        if msg is None:
            return False
        if label not in msg.labels:
            msg.labels.append(label)
        return True

    def remove_label(self, message_id: str, label: str) -> bool:
        msg = self._messages.get(message_id)
        if msg is None:
            return False
        if label in msg.labels:
            msg.labels.remove(label)
        return True

    def delete(self, message_id: str) -> bool:
        return self._messages.pop(message_id, None) is not None

    def create_draft(
        self, to: str, subject: str, body: str, in_reply_to: str | None = None
    ) -> DraftResult:
        draft = DraftResult(draft_id=str(uuid.uuid4()), to=to, subject=subject)
        self._drafts[draft.draft_id] = draft
        return draft

    def forward(self, message_id: str, to: str, note: str | None = None) -> bool:
        return message_id in self._messages

    def send_email(self, to: str, subject: str, body: str) -> bool:
        self.sent.append({"to": to, "subject": subject, "body": body})
        return True

    def list_labels(self) -> list[str]:
        labels: set[str] = set()
        for msg in self._messages.values():
            labels.update(msg.labels)
        return sorted(labels)
