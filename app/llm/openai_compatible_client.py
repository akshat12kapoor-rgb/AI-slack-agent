import json
import time

import httpx

from app.llm.base import LLMClient, LLMProviderError, LLMRateLimitError, LLMResponse, ToolCall
from app.llm.usage import LLMUsageTracker


def _serialize_tool_call_arguments(messages: list[dict]) -> list[dict]:
    """OpenAI-compatible APIs require tool arguments to be a JSON-encoded string.
    The shared conversation history stores them as dicts, so convert only the assistant
    tool_call payloads before they are sent to the provider.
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


def _parse_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text

    if isinstance(payload, dict):
        error = payload.get("error") or payload
        if isinstance(error, dict):
            details = error.get("message") or error.get("detail") or str(error)
            if details:
                return str(details)
        if payload.get("detail"):
            return str(payload["detail"])
        if payload.get("message"):
            return str(payload["message"])
    return str(payload)


class OpenAICompatibleClient(LLMClient):
    """Shared implementation for Groq, Gemini, and Nemotron OpenAI-compatible backends."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 300.0,
        http_client: httpx.Client | None = None,
        extra_payload: dict | None = None,
        provider_name: str = "OpenAI-compatible",
    ):
        self._extra_payload = extra_payload or {}
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._provider_name = provider_name
        self._tracker = LLMUsageTracker()
        self._http = http_client or httpx.Client(timeout=timeout)

    def _retry_delay(self, exc: httpx.HTTPStatusError) -> float:
        retry_after = exc.response.headers.get("Retry-After")
        if retry_after is not None:
            try:
                return max(float(retry_after), 1.0)
            except ValueError:
                pass
        detail = _parse_error_detail(exc.response).lower()
        for token in ("retry after ", "try again in "):
            if token in detail:
                snippet = detail.split(token, 1)[1].split()[0]
                try:
                    return max(float(snippet.rstrip("s")), 1.0)
                except ValueError:
                    break
        return 2.0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        payload: dict = {
            **self._extra_payload,
            "model": self._model,
            "messages": _serialize_tool_call_arguments(messages),
        }
        if tools:
            payload["tools"] = tools

        response = None
        for attempt in range(1, 4):
            try:
                response = self._http.post(
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
                response.raise_for_status()
                break
            except httpx.HTTPStatusError as exc:
                detail = _parse_error_detail(exc.response)
                is_rate_limit = exc.response.status_code == 429 or "rate limit" in detail.lower()
                is_tool_use_failed = "tool_use_failed" in detail.lower() or "tool use failed" in detail.lower()
                if (is_rate_limit or is_tool_use_failed) and attempt < 3:
                    time.sleep(self._retry_delay(exc) * attempt)
                    continue
                if is_rate_limit:
                    raise LLMRateLimitError(
                        self._provider_name,
                        retry_after_seconds=self._retry_delay(exc),
                        detail=detail,
                    ) from exc
                raise LLMProviderError(
                    f"{self._provider_name} failed to respond: {detail}"
                ) from exc
            except httpx.HTTPError as exc:
                raise LLMProviderError(f"{self._provider_name} is unavailable: {exc}") from exc

        if response is None:
            raise LLMProviderError(f"{self._provider_name} failed to respond without a response payload.")

        message = response.json()["choices"][0]["message"]

        tool_calls = [
            ToolCall(
                id=call["id"],
                name=call["function"]["name"],
                arguments=json.loads(call["function"]["arguments"]),
                provider_metadata=call.get("extra_content"),
            )
            for call in message.get("tool_calls", []) or []
        ]
        response_text = message.get("content") or ""
        self._tracker.record_usage(
            self._provider_name.lower(),
            max(len(json.dumps(payload)) // 4, 1),
            max(len(response_text) // 4, 1),
        )
        return LLMResponse(content=response_text or None, tool_calls=tool_calls)
