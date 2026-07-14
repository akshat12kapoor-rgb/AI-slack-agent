from datetime import datetime, timedelta, timezone

import pytest

from app.tools.gmail import provider_factory
from app.tools.gmail.schemas import EmailList, SummarizeRangeArgs, SummarizeTodayArgs
from app.tools.gmail.summarize_tools import SummarizeRangeTool, SummarizeTodayTool


@pytest.fixture(autouse=True)
def _clear_gmail_provider_cache():
    provider_factory._provider_cache.clear()
    yield
    provider_factory._provider_cache.clear()


def test_summarize_today_only_includes_todays_emails():
    tool = SummarizeTodayTool()

    result = tool.execute(SummarizeTodayArgs(account="personal"))

    assert isinstance(result, EmailList)
    # seeded messages from 2 and 5 days ago should be excluded
    subjects = {e.subject for e in result.emails}
    assert not any("booking confirmation" in s.lower() for s in subjects)
    assert not any("following up" in s.lower() for s in subjects)


def test_summarize_range_covers_the_full_seeded_inbox():
    tool = SummarizeRangeTool()
    now = datetime.now(timezone.utc)

    result = tool.execute(
        SummarizeRangeArgs(account="personal", date_from=now - timedelta(days=10), date_to=now)
    )

    assert isinstance(result, EmailList)
    assert len(result.emails) == 5


def test_summarize_range_excludes_emails_outside_the_window():
    tool = SummarizeRangeTool()
    now = datetime.now(timezone.utc)

    result = tool.execute(
        SummarizeRangeArgs(account="personal", date_from=now - timedelta(hours=12), date_to=now)
    )

    subjects = {e.subject for e in result.emails}
    assert not any("invoice" in s.lower() for s in subjects)
