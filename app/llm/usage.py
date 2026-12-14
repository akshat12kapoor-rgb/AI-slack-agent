from dataclasses import dataclass

from app.config.settings import get_settings

DEFAULT_PROVIDER_LIMITS = {
    "groq": 8000,
    "gemini": 150000,
    "nemotron": 100000,
}


@dataclass(frozen=True)
class UsageSnapshot:
    provider: str
    limit_tokens: int
    used_tokens: int
    remaining_tokens: int
    percent_used: float
    percent_remaining: float
    estimated: bool = True


class LLMUsageTracker:
    def __init__(self, limits: dict[str, int] | None = None):
        self._limits = {**DEFAULT_PROVIDER_LIMITS, **(limits or {})}
        self._used: dict[str, int] = {provider: 0 for provider in self._limits}

    def record_usage(self, provider: str, input_tokens: int | float, output_tokens: int | float) -> UsageSnapshot:
        provider_name = (provider or "").lower().strip()
        if not provider_name:
            provider_name = (get_settings().llm_provider or "gemini").lower()
        limit = self._limits.get(provider_name, self._limits["gemini"])
        spent = max(int(float(input_tokens) + float(output_tokens)), 0)
        self._used[provider_name] = self._used.get(provider_name, 0) + spent
        return self.status(provider_name)

    def status(self, provider: str | None = None) -> UsageSnapshot:
        provider_name = (provider or get_settings().llm_provider or "gemini").lower().strip()
        limit = self._limits.get(provider_name, self._limits["gemini"])
        used = self._used.get(provider_name, 0)
        remaining = max(limit - used, 0)
        percent_used = (used / limit * 100.0) if limit else 0.0
        percent_remaining = 100.0 - percent_used
        return UsageSnapshot(
            provider=provider_name,
            limit_tokens=limit,
            used_tokens=used,
            remaining_tokens=remaining,
            percent_used=round(percent_used, 2),
            percent_remaining=round(percent_remaining, 2),
            estimated=True,
        )

    def should_switch(self, provider: str | None = None, threshold: float = 90.0) -> bool:
        snapshot = self.status(provider)
        return snapshot.percent_used >= threshold


def format_provider_status(tracker: LLMUsageTracker, provider: str | None = None) -> str:
    snapshot = tracker.status(provider)
    return (
        f"{snapshot.provider}: {snapshot.used_tokens} / {snapshot.limit_tokens} tokens used "
        f"({snapshot.percent_used:.1f}% depleted, {snapshot.remaining_tokens} remaining)"
    )


def get_usage_tracker() -> LLMUsageTracker:
    return LLMUsageTracker()
