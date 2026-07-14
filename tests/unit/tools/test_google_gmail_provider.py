import base64
from unittest.mock import MagicMock

from googleapiclient.errors import HttpError

from app.tools.gmail.providers.google_provider import GoogleGmailProvider
from app.tools.gmail.schemas import SearchCriteria


def make_provider(service: MagicMock) -> GoogleGmailProvider:
    """Bypasses __init__ (which loads real OAuth credentials) so these tests only
    exercise the Gmail-resource <-> schema translation logic against a mocked service."""
    provider = object.__new__(GoogleGmailProvider)
    provider._service = service
    provider._label_id_to_name = None
    provider._label_name_to_id = None
    return provider


def _not_found_error() -> HttpError:
    return HttpError(MagicMock(status=404), b"not found")


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode()


def _stub_labels(service: MagicMock, labels: list[dict]) -> None:
    service.users.return_value.labels.return_value.list.return_value.execute.return_value = {"labels": labels}


DEFAULT_LABELS = [
    {"id": "INBOX", "name": "INBOX"},
    {"id": "UNREAD", "name": "UNREAD"},
    {"id": "IMPORTANT", "name": "IMPORTANT"},
    {"id": "Label_1", "name": "FOLLOWUP"},
]


def test_search_maps_metadata_to_email_summaries():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.messages.return_value.list.return_value.execute.return_value = {
        "messages": [{"id": "m1"}]
    }
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "snippet": "Hi there",
        "internalDate": "1700000000000",
        "labelIds": ["INBOX", "UNREAD"],
        "payload": {
            "headers": [
                {"name": "From", "value": "a@example.com"},
                {"name": "Subject", "value": "Hello"},
            ]
        },
    }
    provider = make_provider(service)

    results = provider.search(SearchCriteria(account="personal"))

    assert len(results) == 1
    assert results[0].id == "m1"
    assert results[0].sender == "a@example.com"
    assert results[0].subject == "Hello"
    assert results[0].unread is True
    assert set(results[0].labels) == {"INBOX", "UNREAD"}


def test_search_builds_query_from_criteria():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.messages.return_value.list.return_value.execute.return_value = {"messages": []}
    provider = make_provider(service)

    from datetime import datetime, timezone

    provider.search(
        SearchCriteria(
            account="personal",
            sender="boss@work.com",
            unread=True,
            has_attachment=True,
            date_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
    )

    _, kwargs = service.users.return_value.messages.return_value.list.call_args
    assert "from:boss@work.com" in kwargs["q"]
    assert "is:unread" in kwargs["q"]
    assert "has:attachment" in kwargs["q"]
    assert "after:2026/01/01" in kwargs["q"]


def test_search_newsletters_only_filters_non_newsletter_messages():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.messages.return_value.list.return_value.execute.return_value = {
        "messages": [{"id": "m1"}, {"id": "m2"}]
    }

    def fake_get(userId, id, format, metadataHeaders):
        base = {
            "id": id,
            "threadId": id,
            "snippet": "...",
            "internalDate": "1700000000000",
            "labelIds": ["INBOX"],
        }
        if id == "m1":
            base["payload"] = {"headers": [{"name": "List-Unsubscribe", "value": "<mailto:unsub@example.com>"}]}
        else:
            base["payload"] = {"headers": []}
        return MagicMock(execute=MagicMock(return_value=base))

    service.users.return_value.messages.return_value.get.side_effect = fake_get
    provider = make_provider(service)

    results = provider.search(SearchCriteria(account="personal", newsletters_only=True))

    assert [r.id for r in results] == ["m1"]


def test_get_message_extracts_plain_text_body():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "snippet": "...",
        "internalDate": "1700000000000",
        "labelIds": ["INBOX"],
        "payload": {
            "headers": [{"name": "From", "value": "a@example.com"}, {"name": "Subject", "value": "Hi"}],
            "mimeType": "text/plain",
            "body": {"data": _b64("Hello, this is the body.")},
        },
    }
    provider = make_provider(service)

    detail = provider.get_message("m1")

    assert detail is not None
    assert detail.body == "Hello, this is the body."


def test_get_message_strips_html_body():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "snippet": "...",
        "internalDate": "1700000000000",
        "labelIds": ["INBOX"],
        "payload": {
            "headers": [],
            "mimeType": "text/html",
            "body": {"data": _b64("<p>Hello <b>world</b></p>")},
        },
    }
    provider = make_provider(service)

    detail = provider.get_message("m1")

    assert detail.body == "Hello world"


def test_get_message_strips_style_and_script_block_contents():
    # A plain tag-strip leaves <style>/<script> block *contents* behind as if it
    # were visible text -- only the tags themselves get removed, not what's
    # between them. Caught this live against a real HTML newsletter email.
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    html = (
        "<style>table { border-collapse: collapse } .Foo { color: red }</style>"
        "<script>console.log('hi')</script>"
        "<p>Actual message content</p>"
    )
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "snippet": "...",
        "internalDate": "1700000000000",
        "labelIds": ["INBOX"],
        "payload": {"headers": [], "mimeType": "text/html", "body": {"data": _b64(html)}},
    }
    provider = make_provider(service)

    detail = provider.get_message("m1")

    assert detail.body == "Actual message content"


def test_get_message_extracts_body_from_multipart():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "snippet": "...",
        "internalDate": "1700000000000",
        "labelIds": ["INBOX"],
        "payload": {
            "headers": [],
            "mimeType": "multipart/alternative",
            "parts": [
                {"mimeType": "text/plain", "body": {"data": _b64("Plain version")}},
                {"mimeType": "text/html", "body": {"data": _b64("<p>HTML version</p>")}},
            ],
        },
    }
    provider = make_provider(service)

    detail = provider.get_message("m1")

    assert detail.body == "Plain version"


def test_get_message_truncates_long_body():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    long_body = "x" * 5000
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "snippet": "...",
        "internalDate": "1700000000000",
        "labelIds": ["INBOX"],
        "payload": {"headers": [], "mimeType": "text/plain", "body": {"data": _b64(long_body)}},
    }
    provider = make_provider(service)

    detail = provider.get_message("m1")

    assert len(detail.body) < 5000
    assert "truncated" in detail.body


def test_get_message_returns_none_for_unknown_id():
    service = MagicMock()
    service.users.return_value.messages.return_value.get.return_value.execute.side_effect = _not_found_error()
    provider = make_provider(service)

    assert provider.get_message("missing") is None


def test_get_headers_returns_header_dict():
    service = MagicMock()
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "payload": {"headers": [{"name": "List-Unsubscribe", "value": "<mailto:unsub@example.com>"}]}
    }
    provider = make_provider(service)

    headers = provider.get_headers("m1")

    assert headers["List-Unsubscribe"] == "<mailto:unsub@example.com>"


def test_archive_removes_inbox_label():
    service = MagicMock()
    provider = make_provider(service)

    assert provider.archive("m1") is True
    _, kwargs = service.users.return_value.messages.return_value.modify.call_args
    assert kwargs["body"] == {"removeLabelIds": ["INBOX"]}


def test_archive_returns_false_for_unknown_message():
    service = MagicMock()
    service.users.return_value.messages.return_value.modify.return_value.execute.side_effect = _not_found_error()
    provider = make_provider(service)

    assert provider.archive("missing") is False


def test_mark_read_true_removes_unread_label():
    service = MagicMock()
    provider = make_provider(service)

    provider.mark_read("m1", read=True)

    _, kwargs = service.users.return_value.messages.return_value.modify.call_args
    assert kwargs["body"] == {"removeLabelIds": ["UNREAD"]}


def test_mark_read_false_adds_unread_label():
    service = MagicMock()
    provider = make_provider(service)

    provider.mark_read("m1", read=False)

    _, kwargs = service.users.return_value.messages.return_value.modify.call_args
    assert kwargs["body"] == {"addLabelIds": ["UNREAD"]}


def test_add_label_uses_existing_label_id():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    provider = make_provider(service)

    provider.add_label("m1", "FOLLOWUP")

    _, kwargs = service.users.return_value.messages.return_value.modify.call_args
    assert kwargs["body"] == {"addLabelIds": ["Label_1"]}
    service.users.return_value.labels.return_value.create.assert_not_called()


def test_add_label_resolves_system_label_by_uppercase_name():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    provider = make_provider(service)

    provider.add_label("m1", "important")

    _, kwargs = service.users.return_value.messages.return_value.modify.call_args
    assert kwargs["body"] == {"addLabelIds": ["IMPORTANT"]}


def test_add_label_creates_missing_label():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.labels.return_value.create.return_value.execute.return_value = {
        "id": "Label_2",
        "name": "URGENT",
    }
    provider = make_provider(service)

    provider.add_label("m1", "URGENT")

    service.users.return_value.labels.return_value.create.assert_called_once()
    _, kwargs = service.users.return_value.messages.return_value.modify.call_args
    assert kwargs["body"] == {"addLabelIds": ["Label_2"]}


def test_remove_label_does_not_create_missing_label():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    provider = make_provider(service)

    provider.remove_label("m1", "NEVER_SEEN")

    service.users.return_value.labels.return_value.create.assert_not_called()


def test_delete_trashes_message():
    service = MagicMock()
    provider = make_provider(service)

    assert provider.delete("m1") is True
    service.users.return_value.messages.return_value.trash.assert_called_once_with(userId="me", id="m1")


def test_delete_returns_false_for_unknown_message():
    service = MagicMock()
    service.users.return_value.messages.return_value.trash.return_value.execute.side_effect = _not_found_error()
    provider = make_provider(service)

    assert provider.delete("missing") is False


def test_create_draft_returns_draft_result():
    service = MagicMock()
    service.users.return_value.drafts.return_value.create.return_value.execute.return_value = {"id": "d1"}
    provider = make_provider(service)

    result = provider.create_draft(to="a@example.com", subject="Re: Hi", body="Sounds good")

    assert result.draft_id == "d1"
    assert result.to == "a@example.com"
    assert result.subject == "Re: Hi"


def test_create_draft_includes_thread_id_when_replying():
    service = MagicMock()
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {"threadId": "t1"}
    service.users.return_value.drafts.return_value.create.return_value.execute.return_value = {"id": "d1"}
    provider = make_provider(service)

    provider.create_draft(to="a@example.com", subject="Re: Hi", body="Thanks", in_reply_to="m1")

    _, kwargs = service.users.return_value.drafts.return_value.create.call_args
    assert kwargs["body"]["message"]["threadId"] == "t1"


def test_forward_sends_message_and_returns_true():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "threadId": "t1",
        "snippet": "...",
        "internalDate": "1700000000000",
        "labelIds": ["INBOX"],
        "payload": {
            "headers": [{"name": "From", "value": "a@example.com"}, {"name": "Subject", "value": "Original"}],
            "mimeType": "text/plain",
            "body": {"data": _b64("original body")},
        },
    }
    provider = make_provider(service)

    result = provider.forward("m1", to="b@example.com", note="FYI")

    assert result is True
    _, kwargs = service.users.return_value.messages.return_value.send.call_args
    assert kwargs["body"]["threadId"] == "t1"


def test_forward_returns_false_when_original_message_missing():
    service = MagicMock()
    service.users.return_value.messages.return_value.get.return_value.execute.side_effect = _not_found_error()
    provider = make_provider(service)

    assert provider.forward("missing", to="b@example.com") is False


def test_send_email_returns_true_on_success():
    service = MagicMock()
    provider = make_provider(service)

    assert provider.send_email(to="unsub@example.com", subject="unsubscribe", body="unsubscribe") is True


def test_send_email_returns_false_on_http_error():
    service = MagicMock()
    service.users.return_value.messages.return_value.send.return_value.execute.side_effect = HttpError(
        MagicMock(status=500), b"server error"
    )
    provider = make_provider(service)

    assert provider.send_email(to="a@example.com", subject="x", body="y") is False


def test_list_labels_returns_sorted_names():
    service = MagicMock()
    _stub_labels(service, DEFAULT_LABELS)
    provider = make_provider(service)

    assert provider.list_labels() == sorted(label["name"] for label in DEFAULT_LABELS)
