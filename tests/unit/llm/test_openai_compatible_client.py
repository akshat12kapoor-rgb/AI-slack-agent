import json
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


def test_chat_captures_extra_content_as_provider_metadata():
    # Gemini's "thinking" models attach an extra_content.google.thought_signature
    # blob to each tool call that must be echoed back verbatim on a later turn, or
    # the request is rejected outright -- found live against gemini-3-flash-preview.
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
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "list_events", "arguments": "{}"},
                                "extra_content": {"google": {"thought_signature": "opaque-blob"}},
                            }
                        ],
                    }
                }
            ]
        }
    )
    client = make_client(http_client)

    result = client.chat([{"role": "user", "content": "hi"}])

    assert result.tool_calls[0].provider_metadata == {"google": {"thought_signature": "opaque-blob"}}


def test_chat_provider_metadata_defaults_to_none_when_absent():
    http_client = MagicMock()
    http_client.post.return_value = _response(
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {"id": "call_1", "type": "function", "function": {"name": "list_events", "arguments": "{}"}}
                        ],
                    }
                }
            ]
        }
    )
    client = make_client(http_client)

    result = client.chat([{"role": "user", "content": "hi"}])

    assert result.tool_calls[0].provider_metadata is None


def test_chat_omits_tools_key_when_no_tools_given():
    http_client = MagicMock()
    http_client.post.return_value = _response({"choices": [{"message": {"role": "assistant", "content": "hi"}}]})
    client = make_client(http_client)

    client.chat([{"role": "user", "content": "hi"}])

    _, kwargs = http_client.post.call_args
    assert "tools" not in kwargs["json"]


def test_chat_serializes_dict_tool_call_arguments_to_json_string():
    # The shared conversation history stores tool_calls[].function.arguments as a
    # parsed dict (correct for Ollama's native format). Sending that dict as-is to
    # an OpenAI-compatible API on a follow-up turn gets rejected outright (400) --
    # found live against Groq. It must be JSON-string-encoded before sending.
    http_client = MagicMock()
    http_client.post.return_value = _response({"choices": [{"message": {"role": "assistant", "content": "done"}}]})
    client = make_client(http_client)

    history = [
        {"role": "user", "content": "what's on my calendar?"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"id": "call_1", "type": "function", "function": {"name": "list_events", "arguments": {"start": "x"}}}
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "name": "list_events", "content": "{}"},
    ]

    client.chat(history)

    _, kwargs = http_client.post.call_args
    sent_arguments = kwargs["json"]["messages"][1]["tool_calls"][0]["function"]["arguments"]
    assert isinstance(sent_arguments, str)
    assert json.loads(sent_arguments) == {"start": "x"}


def test_chat_leaves_already_string_tool_call_arguments_unchanged():
    http_client = MagicMock()
    http_client.post.return_value = _response({"choices": [{"message": {"role": "assistant", "content": "done"}}]})
    client = make_client(http_client)

    history = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"id": "call_1", "type": "function", "function": {"name": "list_events", "arguments": '{"start": "x"}'}}
            ],
        },
    ]

    client.chat(history)

    _, kwargs = http_client.post.call_args
    sent_arguments = kwargs["json"]["messages"][0]["tool_calls"][0]["function"]["arguments"]
    assert sent_arguments == '{"start": "x"}'
