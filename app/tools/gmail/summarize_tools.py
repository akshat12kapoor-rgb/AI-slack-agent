from datetime import datetime, timezone

from pydantic import BaseModel

from app.tools.gmail.base import GmailTool
from app.tools.gmail.provider_factory import get_gmail_provider
from app.tools.gmail.schemas import EmailList, SearchCriteria, SummarizeRangeArgs, SummarizeTodayArgs


class SummarizeTodayTool(GmailTool):
    name = "gmail_summarize_today"
    description = "Get a compact list of today's emails (sender, subject, snippet) for the given account."
    input_schema = SummarizeTodayArgs
    requires_approval = False
    keywords = GmailTool.keywords | {"today"}
    verbs = frozenset({"summarize"})

    def execute(self, args: SummarizeTodayArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        criteria = SearchCriteria(account=args.account, date_from=today_start, date_to=now, max_results=50)
        return EmailList(emails=provider.search(criteria))


class SummarizeRangeTool(GmailTool):
    name = "gmail_summarize_range"
    description = "Get a compact list of emails (sender, subject, snippet) between two dates for the given account."
    input_schema = SummarizeRangeArgs
    requires_approval = False
    keywords = GmailTool.keywords | {"range", "week", "recent"}
    verbs = frozenset({"summarize"})

    def execute(self, args: SummarizeRangeArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        criteria = SearchCriteria(
            account=args.account, date_from=args.date_from, date_to=args.date_to, max_results=100
        )
        return EmailList(emails=provider.search(criteria))


summarize_today_tool = SummarizeTodayTool()
summarize_range_tool = SummarizeRangeTool()
