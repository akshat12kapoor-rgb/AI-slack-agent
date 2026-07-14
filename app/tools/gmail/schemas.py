from datetime import datetime

from pydantic import BaseModel, Field


class EmailSummary(BaseModel):
    """Everything a list/search result carries — deliberately never the full body,
    so a busy inbox doesn't blow the LLM's context. Gmail's own `snippet` field
    (~100-200 chars) is enough for the model to decide what's worth reading in full.
    """

    id: str
    thread_id: str
    sender: str
    subject: str
    snippet: str
    date: datetime
    labels: list[str]
    unread: bool
    has_attachments: bool
    attachment_names: list[str] = []


class EmailDetail(EmailSummary):
    """A single, explicitly-requested email's full body — plain text, HTML
    stripped, truncated with a marker if long. Only gmail_read_email returns this;
    every list/search-shaped tool returns EmailSummary instead.
    """

    body: str


class EmailList(BaseModel):
    emails: list[EmailSummary]


class EmailResult(BaseModel):
    email: EmailDetail


class SearchCriteria(BaseModel):
    """Structured search input — the provider translates this into Gmail's native
    `q=` query syntax internally, rather than the LLM writing raw query strings
    itself (less prone to hallucinated/malformed queries)."""

    account: str = Field(description="Which account to search, e.g. 'personal', 'work'.")
    sender: str | None = Field(default=None, description="Filter by sender email or name")
    recipient: str | None = Field(default=None, description="Filter by recipient email")
    label: str | None = Field(default=None, description="Filter by Gmail label, e.g. 'INBOX', 'IMPORTANT'")
    unread: bool | None = Field(default=None, description="True for only unread, false for only read")
    date_from: datetime | None = Field(default=None, description="Only messages on/after this date")
    date_to: datetime | None = Field(default=None, description="Only messages on/before this date")
    query: str | None = Field(default=None, description="Free-text keyword/topic search")
    has_attachment: bool | None = Field(default=None)
    important: bool | None = Field(default=None)
    newsletters_only: bool = Field(default=False, description="Only include newsletter/bulk-mail senders")
    max_results: int = Field(default=20, description="Maximum number of emails to return")


class ListUnreadArgs(BaseModel):
    account: str = Field(description="Which account to check, e.g. 'personal', 'work'.")
    max_results: int = Field(default=20, description="Maximum number of emails to return")


class ReadEmailArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Email id, from a prior list/search result")


class SummarizeTodayArgs(BaseModel):
    account: str = Field(description="Which account to summarize, e.g. 'personal', 'work'.")


class SummarizeRangeArgs(BaseModel):
    account: str = Field(description="Which account to summarize, e.g. 'personal', 'work'.")
    date_from: datetime = Field(description="Start of the range, ISO 8601")
    date_to: datetime = Field(description="End of the range, ISO 8601")


class FindArgs(BaseModel):
    account: str = Field(description="Which account to search, e.g. 'personal', 'work'.")


class ArchiveArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Email id, from a prior list/search result")


class MarkReadArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Email id, from a prior list/search result")
    read: bool = Field(description="True to mark as read, false to mark as unread")


class LabelArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Email id, from a prior list/search result")
    label: str = Field(description="Gmail label name, e.g. 'IMPORTANT', 'FOLLOWUP'")


class DeleteEmailArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Email id, from a prior list/search result")


class DraftReplyArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Id of the email being replied to")
    body: str = Field(description="Body text of the reply")


class ForwardArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Id of the email to forward")
    to: str = Field(description="Recipient email address")
    note: str | None = Field(default=None, description="Optional note to add above the forwarded content")


class UnsubscribeArgs(BaseModel):
    account: str = Field(description="Which account this email belongs to.")
    message_id: str = Field(description="Id of the newsletter email to unsubscribe from")


class BulkUnsubscribeArgs(BaseModel):
    account: str = Field(description="Which account these emails belong to.")
    message_ids: list[str] = Field(description="Ids of the newsletter emails to unsubscribe from")


class DraftResult(BaseModel):
    draft_id: str
    to: str
    subject: str


class MutationResult(BaseModel):
    success: bool
    message_id: str


class BulkMutationResult(BaseModel):
    results: list[MutationResult]
