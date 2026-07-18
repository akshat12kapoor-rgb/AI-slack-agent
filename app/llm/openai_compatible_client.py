import json

import httpx

from app.llm.base import LLMClient, LLMResponse, ToolCall


def _serialize_tool_call_arguments(messages: list[dict]) -> list[dict]:
    """The shared conversation history (ConversationStore, CoreAgent's in-loop
    messages) stores tool_calls[].function.arguments as a parsed dict -- correct
    for Ollama's native format, which round-trips a dict either way. OpenAI-compatible
    APIs require that same field to be a JSON-encoded *string*; sending a dict there
    is rejected outright (400) on any turn following a tool call. Only assistant
    messages carry tool_calls, so only those need adjusting.
    """
    result = []
    for message in messages:
        if not message.get("tool_calls"):
            result.append(message)
            continue

        adjusted = dict(message)
        adjusted["tool_calls"] = [
            {
                **call,
                "function": {
                    **call["function"],
                    "arguments": call["function"]["arguments"]
                    if isinstance(call["function"]["arguments"], str)
                    else json.dumps(call["function"]["arguments"]),
                },
            }
            for call in message["tool_calls"]
        ]
        result.append(adjusted)
    return result


class OpenAICompatibleClient(LLMClient):
    """Works with any OpenAI-compatible chat completions endpoint. Groq and Gemini's
    OpenAI-compatibility layer both use this exact request/response shape, so one
    implementation covers both instead of duplicating HTTP/parsing logic per provider.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 300.0,
        http_client: httpx.Client | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._http = http_client or httpx.Client(timeout=timeout)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        payload: dict = {"model": self._model, "messages": _serialize_tool_call_arguments(messages)}
        if tools:
            payload["tools"] = tools

        response = self._http.post(
            f"{self._base_url}/chat/completions",
            json=payload,
            headers={"Authorization": f"Bearer {self._api_key}"},
        )
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]

        tool_calls = [
            ToolCall(
                id=call["id"],
                name=call["function"]["name"],
                # Unlike Ollama's native format, OpenAI-compatible APIs return
                # tool call arguments as a JSON-encoded string, not a parsed object.
                arguments=json.loads(call["function"]["arguments"]),
                # Gemini attaches an "extra_content" blob (thought_signature) to each
                # tool call that must come back verbatim on a later turn -- carry it
                # through as opaque metadata. Ollama/Groq don't send this key, so
                # provider_metadata stays None for them.
                provider_metadata=call.get("extra_content"),
            )
            for call in message.get("tool_calls", []) or []
        ]
        return LLMResponse(content=message.get("content") or None, tool_calls=tool_calls)
