from types import SimpleNamespace

import pytest

from app.llm.base import LLMResponse
from app.tools.gmail import insight_tools, provider_factory
from app.tools.gmail.insight_tools import (
    FindDeadlinesTool,
    FindInvoicesTool,
    FindNewslettersTool,
    FindRequiresReplyTool,
    FindTravelTool,
    FindWaitingResponsesTool,
)
from app.tools.gmail.schemas import EmailList, FindArgs
from tests.fakes import FakeLLMClient


@pytest.fixture(autouse=True)
def _clear_gmail_provider_cache():
    provider_factory._provider_cache.clear()
    yield
    provider_factory._provider_cache.clear()


def test_find_invoices_matches_seeded_invoice_email(monkeypatch):
    monkeypatch.setattr(insight_tools, "_llm_client", FakeLLMClient(responses=[]))
    result = FindInvoicesTool().execute(FindArgs(account="personal"))

    assert isinstance(result, EmailList)
    assert any("invoice" in e.subject.lower() for e in result.emails)


def test_find_travel_matches_seeded_travel_email(monkeypatch):
    monkeypatch.setattr(insight_tools, "_llm_client", FakeLLMClient(responses=[]))
    result = FindTravelTool().execute(FindArgs(account="personal"))

    assert any("booking confirmation" in e.subject.lower() for e in result.emails)


def test_find_newsletters_matches_seeded_newsletter_without_llm(monkeypatch):
    monkeypatch.setattr(insight_tools, "_llm_client", FakeLLMClient(responses=[]))
    result = FindNewslettersTool().execute(FindArgs(account="personal"))

    assert len(result.emails) == 1
    assert "tech" in result.emails[0].sender.lower()


def test_find_requires_reply_matches_direct_question_via_heuristic(monkeypatch):
    # "can you review by Friday?" hits the REPLY_KEYWORDS heuristic directly, so
    # this match doesn't depend on the LLM call at all -- the seeded invoice
    # email is unread with no reply keywords and an ordinary-looking sender, so
    # it's genuinely ambiguous and does trigger one LLM call; respond "no match".
    fake_llm = FakeLLMClient(responses=[LLMResponse(content="[]")])
    monkeypatch.setattr(insight_tools, "_llm_client", fake_llm)

    result = FindRequiresReplyTool().execute(FindArgs(account="personal"))

    assert any("planning doc" in e.subject.lower() for e in result.emails)


def test_find_deadlines_falls_back_to_llm_for_ambiguous_phrasing(monkeypatch):
    # The seeded invoice email ("due by Aug 1") is heuristically decisive, but
    # the planning email ("by Friday") is ambiguous and needs the LLM to confirm
    # it's actually about a deadline.
    fake_llm = FakeLLMClient(responses=[LLMResponse(content="[0]")])
    monkeypatch.setattr(insight_tools, "_llm_client", fake_llm)

    result = FindDeadlinesTool().execute(FindArgs(account="personal"))

    assert len(fake_llm.calls) == 1
    subjects = {e.subject.lower() for e in result.emails}
    assert any("invoice" in s for s in subjects)  # heuristic match, no LLM needed
    assert any("planning doc" in s for s in subjects)  # LLM-confirmed match


def test_find_waiting_responses_matches_old_sent_email(monkeypatch):
    # The seeded "sent" message's sender (me@gmail.com) needs to match the
    # account's own email for the heuristic to recognize it as self-sent --
    # stub the registry rather than relying on real config/accounts.json's
    # actual email for the "personal" account.
    stub_registry = SimpleNamespace(get=lambda account_id: SimpleNamespace(email="me@gmail.com"))
    monkeypatch.setattr(insight_tools, "get_account_registry", lambda: stub_registry)

    result = FindWaitingResponsesTool().execute(FindArgs(account="personal"))

    assert any("following up" in e.subject.lower() for e in result.emails)
