import pytest

from app.tools.gmail import provider_factory
from app.tools.gmail.mutate_tools import (
    AddLabelTool,
    ArchiveTool,
    DeleteEmailTool,
    MarkReadTool,
    RemoveLabelTool,
)
from app.tools.gmail.schemas import (
    ArchiveArgs,
    DeleteEmailArgs,
    LabelArgs,
    MarkReadArgs,
    MutationResult,
    SearchCriteria,
)


@pytest.fixture(autouse=True)
def _clear_gmail_provider_cache():
    provider_factory._provider_cache.clear()
    yield
    provider_factory._provider_cache.clear()


def _first_message_id(account: str = "personal") -> str:
    provider = provider_factory.get_gmail_provider(account)
    return provider.search(SearchCriteria(account=account))[0].id


def test_archive_removes_inbox_label():
    message_id = _first_message_id()
    result = ArchiveTool().execute(ArchiveArgs(account="personal", message_id=message_id))

    assert isinstance(result, MutationResult)
    assert result.success is True
    provider = provider_factory.get_gmail_provider("personal")
    assert "INBOX" not in provider.get_message(message_id).labels


def test_archive_unknown_message_returns_false():
    result = ArchiveTool().execute(ArchiveArgs(account="personal", message_id="does-not-exist"))
    assert result.success is False


def test_mark_read_toggles_unread_state():
    message_id = _first_message_id()
    MarkReadTool().execute(MarkReadArgs(account="personal", message_id=message_id, read=True))

    provider = provider_factory.get_gmail_provider("personal")
    assert provider.get_message(message_id).unread is False


def test_add_and_remove_label():
    message_id = _first_message_id()
    AddLabelTool().execute(LabelArgs(account="personal", message_id=message_id, label="FOLLOWUP"))

    provider = provider_factory.get_gmail_provider("personal")
    assert "FOLLOWUP" in provider.get_message(message_id).labels

    RemoveLabelTool().execute(LabelArgs(account="personal", message_id=message_id, label="FOLLOWUP"))
    assert "FOLLOWUP" not in provider.get_message(message_id).labels


def test_delete_removes_message():
    message_id = _first_message_id()
    result = DeleteEmailTool().execute(DeleteEmailArgs(account="personal", message_id=message_id))

    assert result.success is True
    provider = provider_factory.get_gmail_provider("personal")
    assert provider.get_message(message_id) is None
