from app.llm.usage import LLMUsageTracker, format_provider_status


def test_usage_tracker_tracks_percent_remaining() -> None:
    tracker = LLMUsageTracker()

    tracker.record_usage("groq", 1200, 600)
    snapshot = tracker.status("groq")

    assert snapshot.provider == "groq"
    assert snapshot.percent_used >= 0.0
    assert snapshot.remaining_tokens >= 0
    assert snapshot.limit_tokens > 0


def test_format_provider_status_includes_percentages() -> None:
    tracker = LLMUsageTracker()
    tracker.record_usage("gemini", 2000, 500)

    text = format_provider_status(tracker, "gemini")

    assert "gemini" in text.lower()
    assert "%" in text
