from datetime import datetime, timezone

import httpx
import pytest

from app.tools.gmail import provider_factory
from app.tools.gmail.providers.mock_provider import MockGmailProvider, _MockMessage
from app.tools.gmail.schemas import BulkMutationResult, BulkUnsubscribeArgs, MutationResult, UnsubscribeArgs
from app.tools.gmail.unsubscribe_tools import BulkUnsubscribeTool, UnsubscribeTool


@pytest.fixture(autouse=True)
def _clear_gmail_provider_cache():
    provider_factory._provider_cache.clear()
    yield
    provider_factory._provider_cache.clear()


def _seed(account_id: str, headers: dict[str, str]) -> str:
    message_id = f"{account_id}-msg"
    provider_factory._provider_cache[account_id] = MockGmailProvider(
        initial_messages=[
            _MockMessage(
                id=message_id,
                thread_id=message_id,
                sender="newsletter@example.com",
                recipient="me@gmail.com",
                subject="A newsletter",
                snippet="...",
                body="...",
                date=datetime.now(timezone.utc),
                labels=["INBOX"],
                headers=headers,
            )
        ]
    )
    return message_id


def test_unsubscribe_one_click_posts_to_url(monkeypatch):
    message_id = _seed(
        "one-click",
        {
            "List-Unsubscribe": "<https://example.com/unsub?id=1>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    posted = {}

    def fake_post(url, data=None, timeout=None):
        posted["url"] = url
        posted["data"] = data
        return httpx.Response(status_code=200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)

    result = UnsubscribeTool().execute(UnsubscribeArgs(account="one-click", message_id=message_id))

    assert isinstance(result, MutationResult)
    assert result.success is True
    assert posted["url"] == "https://example.com/unsub?id=1"


def test_unsubscribe_non_one_click_url_falls_back_to_get(monkeypatch):
    message_id = _seed("plain-url", {"List-Unsubscribe": "<https://example.com/unsub?id=2>"})
    called = {}

    def fake_get(url, timeout=None):
        called["url"] = url
        return httpx.Response(status_code=200, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)

    result = UnsubscribeTool().execute(UnsubscribeArgs(account="plain-url", message_id=message_id))

    assert result.success is True
    assert called["url"] == "https://example.com/unsub?id=2"


def test_unsubscribe_mailto_sends_email_via_provider():
    message_id = _seed("mailto-case", {"List-Unsubscribe": "<mailto:unsub@example.com>"})

    result = UnsubscribeTool().execute(UnsubscribeArgs(account="mailto-case", message_id=message_id))

    assert result.success is True
    provider = provider_factory.get_gmail_provider("mailto-case")
    assert provider.sent[0]["to"] == "unsub@example.com"


def test_unsubscribe_returns_false_when_no_target_found():
    message_id = _seed("no-target", {})

    result = UnsubscribeTool().execute(UnsubscribeArgs(account="no-target", message_id=message_id))

    assert result.success is False


def test_unsubscribe_returns_false_on_http_error(monkeypatch):
    message_id = _seed("http-fail", {"List-Unsubscribe": "<https://example.com/unsub?id=3>"})

    def fake_get(url, timeout=None):
        raise httpx.ConnectError("boom", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)

    result = UnsubscribeTool().execute(UnsubscribeArgs(account="http-fail", message_id=message_id))

    assert result.success is False


def test_bulk_unsubscribe_returns_one_result_per_message():
    account_id = "bulk-case"
    provider_factory._provider_cache[account_id] = MockGmailProvider(
        initial_messages=[
            _MockMessage(
                id=f"m{i}",
                thread_id=f"m{i}",
                sender=f"newsletter{i}@example.com",
                recipient="me@gmail.com",
                subject="Newsletter",
                snippet="...",
                body="...",
                date=datetime.now(timezone.utc),
                labels=["INBOX"],
                headers={"List-Unsubscribe": f"<mailto:unsub{i}@example.com>"},
            )
            for i in range(3)
        ]
    )
    ids = [f"m{i}" for i in range(3)]

    result = BulkUnsubscribeTool().execute(BulkUnsubscribeArgs(account=account_id, message_ids=ids))

    assert isinstance(result, BulkMutationResult)
    assert len(result.results) == 3
    assert all(r.success for r in result.results)
