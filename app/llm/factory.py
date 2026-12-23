from app.config.settings import Settings
from app.llm.base import LLMClient
from app.llm.openai_compatible_client import OpenAICompatibleClient

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_REASONING_PAYLOAD = {"reasoning_effort": "low", "include_reasoning": False}
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
NEMOTRON_BASE_URL = "https://integrate.api.nvidia.com/v1"


def build_llm_client(settings: Settings) -> LLMClient:
    """Single place that turns Settings.llm_provider into a concrete LLMClient."""
    provider = (settings.llm_provider or "").lower()

    if provider in {"", "gemini"}:
        return OpenAICompatibleClient(
            base_url=GEMINI_BASE_URL,
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout=settings.llm_timeout_seconds,
            provider_name="Gemini",
        )
    if provider == "groq":
        return OpenAICompatibleClient(
            base_url=GROQ_BASE_URL,
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            timeout=settings.llm_timeout_seconds,
            extra_payload=GROQ_REASONING_PAYLOAD,
            provider_name="Groq",
        )
    if provider == "nemotron":
        return OpenAICompatibleClient(
            base_url=NEMOTRON_BASE_URL,
            api_key=settings.nemotron_api_key,
            model=settings.nemotron_model,
            timeout=settings.llm_timeout_seconds,
            provider_name="Nemotron",
        )
    if provider == "ollama":
        raise ValueError("Ollama support has been removed. Configure llm_provider as gemini, groq, or nemotron.")
    raise ValueError(f"Unsupported llm_provider: {settings.llm_provider}")
