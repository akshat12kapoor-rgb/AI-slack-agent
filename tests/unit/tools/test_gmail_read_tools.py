import pytest

from app.tools.gmail import provider_factory
from app.tools.gmail.read_tools import ListUnreadTool, ReadEmailTool, SearchTool
from app.tools.gmail.schemas import (
    EmailList,
    EmailResult,
    ListUnreadArgs,
    ReadEmailArgs,
    SearchCriteria,
)


@pytest.fixture(autouse=True)
def _clear_gmail_provider_cache():
    """Tools resolve their provider per-call via the module-level cache in
    provider_factory, keyed by account id -- clear it so each test gets a fresh
    MockGmailProvider even when reusing the same account id string."""
    provider_factory._provider_cache.clear()
    yield
    provider_factory._provider_cache.clear()


def test_list_unread_returns_only_unread_emails():
    tool = ListUnreadTool()

    result = tool.execute(ListUnreadArgs(account="personal"))

    assert isinstance(result, EmailList)
    assert len(result.emails) > 0
    assert all(e.unread for e in result.emails)


def test_read_email_returns_full_body():
    provider = provider_factory.get_gmail_provider("personal")
    target = provider.search(SearchCriteria(account="personal", sender="manager@company.com"))[0]
    tool = ReadEmailTool()

    result = tool.execute(ReadEmailArgs(account="personal", message_id=target.id))

    assert isinstance(result, EmailResult)
    assert "planning doc" in result.email.body


def test_read_email_unknown_id_raises():
    tool = ReadEmailTool()
    with pytest.raises(ValueError):
        tool.execute(ReadEmailArgs(account="personal", message_id="does-not-exist"))


def test_search_filters_by_sender():
    tool = SearchTool()

    result = tool.execute(SearchCriteria(account="personal", sender="billing@cloudhost.com"))

    assert isinstance(result, EmailList)
    assert len(result.emails) == 1
    assert "invoice" in result.emails[0].subject.lower()


def test_search_uses_a_separate_provider_instance_per_account():
    personal_tool_result = SearchTool().execute(SearchCriteria(account="personal"))
    work_tool_result = SearchTool().execute(SearchCriteria(account="work"))

    # both accounts get their own independently-seeded mock inbox
    assert len(personal_tool_result.emails) == 5
    assert len(work_tool_result.emails) == 5
    assert provider_factory.get_gmail_provider("personal") is not provider_factory.get_gmail_provider("work")
