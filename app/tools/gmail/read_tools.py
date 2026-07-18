from pydantic import BaseModel

from app.tools.gmail.base import GmailTool
from app.tools.gmail.provider_factory import get_gmail_provider
from app.tools.gmail.schemas import (
    EmailList,
    EmailResult,
    ListUnreadArgs,
    ReadEmailArgs,
    SearchCriteria,
)


class ListUnreadTool(GmailTool):
    name = "gmail_list_unread"
    description = "List unread emails for the given account."
    input_schema = ListUnreadArgs
    requires_approval = False
    keywords = GmailTool.keywords | {"unread"}
    verbs = frozenset({"check", "list"})

    def execute(self, args: ListUnreadArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        criteria = SearchCriteria(account=args.account, unread=True, max_results=args.max_results)
        return EmailList(emails=provider.search(criteria))


class ReadEmailTool(GmailTool):
    name = "gmail_read_email"
    description = "Read the full content of a single email by its id (from a prior list/search result)."
    input_schema = ReadEmailArgs
    requires_approval = False
    verbs = frozenset({"read", "open"})

    def execute(self, args: ReadEmailArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        email = provider.get_message(args.message_id)
        if email is None:
            raise ValueError(f"No email found with id {args.message_id}")
        return EmailResult(email=email)


class SearchTool(GmailTool):
    name = "gmail_search"
    description = (
        "Search emails using structured criteria: sender, recipient, label, unread, "
        "date range, free-text keyword/topic, attachments, importance, or newsletters only."
    )
    input_schema = SearchCriteria
    requires_approval = False
    verbs = frozenset({"search", "find"})

    def execute(self, args: SearchCriteria) -> BaseModel:
        provider = get_gmail_provider(args.account)
        return EmailList(emails=provider.search(args))


list_unread_tool = ListUnreadTool()
read_email_tool = ReadEmailTool()
search_tool = SearchTool()
