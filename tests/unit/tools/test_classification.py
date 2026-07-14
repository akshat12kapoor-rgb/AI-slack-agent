from datetime import datetime, timezone

from app.llm.base import LLMResponse
from app.tools.gmail.classification import HeuristicVerdict, classify
from app.tools.gmail.schemas import EmailSummary
from tests.fakes import FakeLLMClient


def _email(id_: str, subject: str = "Subject", snippet: str = "Snippet") -> EmailSummary:
    return EmailSummary(
        id=id_,
        thread_id=id_,
        sender="someone@example.com",
        subject=subject,
        snippet=snippet,
        date=datetime.now(timezone.utc),
        labels=["INBOX"],
        unread=True,
        has_attachments=False,
    )


def test_classify_confirms_heuristic_matches_without_calling_llm():
    emails = [_email("1"), _email("2")]

    def heuristic(email):
        return HeuristicVerdict.MATCH if email.id == "1" else HeuristicVerdict.NO_MATCH

    llm = FakeLLMClient(responses=[])  # would raise IndexError if called

    result = classify(emails, heuristic, "test category", llm)

    assert [e.id for e in result] == ["1"]


def test_classify_drops_no_match_without_calling_llm():
    emails = [_email("1")]
    llm = FakeLLMClient(responses=[])

    result = classify(emails, lambda e: HeuristicVerdict.NO_MATCH, "test category", llm)

    assert result == []


def test_classify_sends_ambiguous_candidates_to_llm_in_one_batched_call():
    emails = [_email("1"), _email("2"), _email("3")]
    llm = FakeLLMClient(responses=[LLMResponse(content="[0, 2]")])

    result = classify(emails, lambda e: HeuristicVerdict.AMBIGUOUS, "test category", llm)

    assert len(llm.calls) == 1
    assert [e.id for e in result] == ["1", "3"]


def test_classify_merges_heuristic_matches_and_llm_confirmed_matches():
    emails = [_email("1"), _email("2"), _email("3")]

    def heuristic(email):
        if email.id == "1":
            return HeuristicVerdict.MATCH
        if email.id == "2":
            return HeuristicVerdict.NO_MATCH
        return HeuristicVerdict.AMBIGUOUS

    llm = FakeLLMClient(responses=[LLMResponse(content="[0]")])

    result = classify(emails, heuristic, "test category", llm)

    assert {e.id for e in result} == {"1", "3"}


def test_classify_with_no_llm_only_returns_heuristic_matches():
    emails = [_email("1")]

    result = classify(emails, lambda e: HeuristicVerdict.AMBIGUOUS, "test category", llm=None)

    assert result == []


def test_classify_handles_malformed_llm_response_gracefully():
    emails = [_email("1")]
    llm = FakeLLMClient(responses=[LLMResponse(content="not json")])

    result = classify(emails, lambda e: HeuristicVerdict.AMBIGUOUS, "test category", llm)

    assert result == []
