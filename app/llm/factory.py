from app.config.settings import Settings
from app.llm.base import LLMClient
from app.llm.ollama_client import OllamaClient
from app.llm.openai_compatible_client import OpenAICompatibleClient

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


def build_llm_client(settings: Settings) -> LLMClient:
    """Single place that turns Settings.llm_provider into a concrete LLMClient --
    used by both the FastAPI DI layer (app/api/deps.py) and any Tool that needs its
    own LLM access (app/tools/gmail/insight_tools.py), so provider selection isn't
    duplicated across call sites.
    """
    if settings.llm_provider == "groq":
        return OpenAICompatibleClient(
            base_url=GROQ_BASE_URL,
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            timeout=settings.llm_timeout_seconds,
        )
    if settings.llm_provider == "gemini":
        return OpenAICompatibleClient(
            base_url=GEMINI_BASE_URL,
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout=settings.llm_timeout_seconds,
        )
    return OllamaClient(
        host=settings.ollama_host, model=settings.ollama_model, timeout=settings.llm_timeout_seconds
    )
