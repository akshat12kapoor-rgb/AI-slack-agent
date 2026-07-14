from app.tools.gmail.providers.mock_provider import MockGmailProvider
from app.tools.gmail.schemas import SearchCriteria


def test_search_with_no_criteria_returns_all_seeded_messages_newest_first():
    provider = MockGmailProvider()

    results = provider.search(SearchCriteria(account="personal"))

    assert len(results) == 5
    assert results == sorted(results, key=lambda e: e.date, reverse=True)


def test_search_filters_by_sender():
    provider = MockGmailProvider()

    results = provider.search(SearchCriteria(account="personal", sender="billing@cloudhost.com"))

    assert len(results) == 1
    assert "invoice" in results[0].subject.lower()


def test_search_filters_by_unread():
    provider = MockGmailProvider()

    unread = provider.search(SearchCriteria(account="personal", unread=True))
    read = provider.search(SearchCriteria(account="personal", unread=False))

    assert all(e.unread for e in unread)
    assert all(not e.unread for e in read)
    assert len(unread) + len(read) == 5


def test_search_newsletters_only_finds_the_seeded_newsletter():
    provider = MockGmailProvider()

    results = provider.search(SearchCriteria(account="personal", newsletters_only=True))

    assert len(results) == 1
    assert "tech" in results[0].sender.lower()


def test_search_query_matches_subject_and_body():
    provider = MockGmailProvider()

    results = provider.search(SearchCriteria(account="personal", query="boarding pass"))

    assert len(results) == 1
    assert "flight" in results[0].subject.lower()


def test_get_message_returns_full_body():
    provider = MockGmailProvider()
    target = provider.search(SearchCriteria(account="personal", sender="manager@company.com"))[0]

    detail = provider.get_message(target.id)

    assert detail is not None
    assert "planning doc" in detail.body


def test_get_message_returns_none_for_unknown_id():
    provider = MockGmailProvider()

    assert provider.get_message("does-not-exist") is None


def test_archive_removes_inbox_label():
    provider = MockGmailProvider()
    target = provider.search(SearchCriteria(account="personal", sender="manager@company.com"))[0]

    assert provider.archive(target.id) is True
    assert "INBOX" not in provider.get_message(target.id).labels


def test_mark_read_toggles_unread_label():
    provider = MockGmailProvider()
    target = provider.search(SearchCriteria(account="personal", unread=True))[0]

    assert provider.mark_read(target.id, read=True) is True
    assert provider.get_message(target.id).unread is False

    assert provider.mark_read(target.id, read=False) is True
    assert provider.get_message(target.id).unread is True


def test_add_and_remove_label():
    provider = MockGmailProvider()
    target = provider.search(SearchCriteria(account="personal"))[0]

    assert provider.add_label(target.id, "FOLLOWUP") is True
    assert "FOLLOWUP" in provider.get_message(target.id).labels

    assert provider.remove_label(target.id, "FOLLOWUP") is True
    assert "FOLLOWUP" not in provider.get_message(target.id).labels


def test_delete_removes_message_and_returns_false_for_unknown_id():
    provider = MockGmailProvider()
    target = provider.search(SearchCriteria(account="personal"))[0]

    assert provider.delete(target.id) is True
    assert provider.get_message(target.id) is None
    assert provider.delete(target.id) is False


def test_create_draft_returns_draft_result():
    provider = MockGmailProvider()

    draft = provider.create_draft(to="someone@example.com", subject="Re: Hi", body="Sounds good.")

    assert draft.to == "someone@example.com"
    assert draft.subject == "Re: Hi"


def test_forward_returns_false_for_unknown_message():
    provider = MockGmailProvider()

    assert provider.forward("does-not-exist", to="someone@example.com") is False


def test_get_headers_returns_empty_dict_for_message_without_headers():
    provider = MockGmailProvider()
    target = provider.search(SearchCriteria(account="personal", sender="manager@company.com"))[0]

    assert provider.get_headers(target.id) == {}


def test_get_headers_returns_stored_headers_for_newsletter():
    provider = MockGmailProvider()
    target = provider.search(SearchCriteria(account="personal", newsletters_only=True))[0]

    headers = provider.get_headers(target.id)

    assert "List-Unsubscribe" in headers
