from unittest.mock import MagicMock

from app.llm.base import LLMResponse
from app.llm.openai_compatible_client import OpenAICompatibleClient


def make_client(http_client: MagicMock) -> OpenAICompatibleClient:
    return OpenAICompatibleClient(
        base_url="https://api.example.com/v1", api_key="test-key", model="test-model", http_client=http_client
    )


def _response(payload: dict) -> MagicMock:
    response = MagicMock()
    response.json.return_value = payload
    return response


def test_chat_sends_bearer_auth_and_model():
    http_client = MagicMock()
    http_client.post.return_value = _response({"choices": [{"message": {"role": "assistant", "content": "hi"}}]})
    client = make_client(http_client)

    client.chat([{"role": "user", "content": "hello"}])

    _, kwargs = http_client.post.call_args
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"
    assert kwargs["json"]["model"] == "test-model"


def test_chat_returns_plain_content_when_no_tool_calls():
    http_client = MagicMock()
    http_client.post.return_value = _response(
        {"choices": [{"message": {"role": "assistant", "content": "Hello there"}}]}
    )
    client = make_client(http_client)

    result = client.chat([{"role": "user", "content": "hi"}])

    assert isinstance(result, LLMResponse)
    assert result.content == "Hello there"
    assert result.tool_calls == []


def test_chat_parses_tool_calls_with_json_string_arguments():
    # OpenAI-compatible APIs (unlike Ollama's native format) return tool call
    # arguments as a JSON-encoded string, not a parsed object.
    http_client = MagicMock()
    http_client.post.return_value = _response(
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_abc123",
                                "type": "function",
                                "function": {"name": "gmail_search", "arguments": '{"account": "personal"}'},
                            }
                        ],
                    }
                }
            ]
        }
    )
    client = make_client(http_client)

    result = client.chat([{"role": "user", "content": "search"}], tools=[{"type": "function", "function": {}}])

    assert len(result.tool_calls) == 1
    call = result.tool_calls[0]
    assert call.id == "call_abc123"
    assert call.name == "gmail_search"
    assert call.arguments == {"account": "personal"}


def test_chat_omits_tools_key_when_no_tools_given():
    http_client = MagicMock()
    http_client.post.return_value = _response({"choices": [{"message": {"role": "assistant", "content": "hi"}}]})
    client = make_client(http_client)

    client.chat([{"role": "user", "content": "hi"}])

    _, kwargs = http_client.post.call_args
    assert "tools" not in kwargs["json"]
