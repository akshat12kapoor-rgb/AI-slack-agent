from app.config.settings import Settings
from app.llm.factory import GEMINI_BASE_URL, GROQ_BASE_URL, build_llm_client
from app.llm.ollama_client import OllamaClient
from app.llm.openai_compatible_client import OpenAICompatibleClient


def test_defaults_to_ollama():
    settings = Settings(llm_provider="ollama", ollama_host="http://localhost:11434", ollama_model="qwen2.5:7b")

    client = build_llm_client(settings)

    assert isinstance(client, OllamaClient)


def test_selects_groq():
    settings = Settings(llm_provider="groq", groq_api_key="key", groq_model="llama-3.3-70b-versatile")

    client = build_llm_client(settings)

    assert isinstance(client, OpenAICompatibleClient)
    assert client._base_url == GROQ_BASE_URL
    assert client._model == "llama-3.3-70b-versatile"
    assert client._api_key == "key"


def test_selects_gemini():
    settings = Settings(llm_provider="gemini", gemini_api_key="key2", gemini_model="gemini-2.0-flash")

    client = build_llm_client(settings)

    assert isinstance(client, OpenAICompatibleClient)
    assert client._base_url == GEMINI_BASE_URL
    assert client._model == "gemini-2.0-flash"
