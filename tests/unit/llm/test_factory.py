from app.config.settings import Settings
from app.llm.factory import GEMINI_BASE_URL, GROQ_BASE_URL, NEMOTRON_BASE_URL, build_llm_client
from app.llm.openai_compatible_client import OpenAICompatibleClient


def test_defaults_to_gemini():
    settings = Settings(llm_provider="gemini", gemini_api_key="key2", gemini_model="gemini-2.0-flash")

    client = build_llm_client(settings)

    assert isinstance(client, OpenAICompatibleClient)
    assert client._base_url == GEMINI_BASE_URL
    assert client._model == "gemini-2.0-flash"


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


def test_selects_nemotron():
    settings = Settings(llm_provider="nemotron", nemotron_api_key="key3", nemotron_model="nvidia/llama-3.1-nemotron-70b-instruct")

    client = build_llm_client(settings)

    assert isinstance(client, OpenAICompatibleClient)
    assert client._base_url == NEMOTRON_BASE_URL
    assert client._model == "nvidia/llama-3.1-nemotron-70b-instruct"
