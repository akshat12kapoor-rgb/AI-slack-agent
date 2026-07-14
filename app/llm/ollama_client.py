import httpx

from app.llm.base import LLMClient, LLMResponse, ToolCall


class OllamaClient(LLMClient):
    def __init__(
        self, host: str, model: str, timeout: float = 300.0, http_client: httpx.Client | None = None
    ):
        self._host = host.rstrip("/")
        self._model = model
        self._http = http_client or httpx.Client(timeout=timeout)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        payload: dict = {"model": self._model, "messages": messages, "stream": False}
        if tools:
            payload["tools"] = tools

        response = self._http.post(f"{self._host}/api/chat", json=payload)
        response.raise_for_status()
        message = response.json()["message"]

        tool_calls = [
            ToolCall(name=call["function"]["name"], arguments=call["function"]["arguments"])
            for call in message.get("tool_calls", []) or []
        ]
        return LLMResponse(content=message.get("content") or None, tool_calls=tool_calls)
