import pytest

from app.tools.gmail import provider_factory
from app.tools.gmail.compose_tools import DraftReplyTool, ForwardTool
from app.tools.gmail.schemas import DraftReplyArgs, DraftResult, ForwardArgs, MutationResult, SearchCriteria


@pytest.fixture(autouse=True)
def _clear_gmail_provider_cache():
    provider_factory._provider_cache.clear()
    yield
    provider_factory._provider_cache.clear()


def test_draft_reply_addresses_the_original_sender_with_re_subject():
    provider = provider_factory.get_gmail_provider("personal")
    original = provider.search(SearchCriteria(account="personal", sender="manager@company.com"))[0]

    result = DraftReplyTool().execute(
        DraftReplyArgs(account="personal", message_id=original.id, body="Looks good, thanks!")
    )

    assert isinstance(result, DraftResult)
    assert result.to == "manager@company.com"
    assert result.subject == "Re: Q3 planning doc — can you review by Friday?"


def test_draft_reply_does_not_double_prefix_existing_re_subject():
    # simulate an already-"Re:"-prefixed subject via a direct mock message
    from datetime import datetime, timezone

    from app.tools.gmail.providers.mock_provider import MockGmailProvider, _MockMessage

    provider_factory._provider_cache["re-test"] = MockGmailProvider(
        initial_messages=[
            _MockMessage(
                id="m1",
                thread_id="t1",
                sender="a@example.com",
                recipient="me@gmail.com",
                subject="Re: Already a reply",
                snippet="...",
                body="...",
                date=datetime.now(timezone.utc),
                labels=["INBOX"],
            )
        ]
    )

    result = DraftReplyTool().execute(DraftReplyArgs(account="re-test", message_id="m1", body="Thanks!"))

    assert result.subject == "Re: Already a reply"


def test_draft_reply_unknown_message_raises():
    with pytest.raises(ValueError):
        DraftReplyTool().execute(DraftReplyArgs(account="personal", message_id="does-not-exist", body="Hi"))


def test_forward_returns_success_for_known_message():
    provider = provider_factory.get_gmail_provider("personal")
    target = provider.search(SearchCriteria(account="personal"))[0]

    result = ForwardTool().execute(
        ForwardArgs(account="personal", message_id=target.id, to="someone@example.com", note="FYI")
    )

    assert isinstance(result, MutationResult)
    assert result.success is True


def test_forward_unknown_message_returns_false():
    result = ForwardTool().execute(
        ForwardArgs(account="personal", message_id="does-not-exist", to="someone@example.com")
    )
    assert result.success is False
