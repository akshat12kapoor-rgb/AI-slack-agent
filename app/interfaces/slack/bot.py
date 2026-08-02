import os

import httpx
import structlog
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from app.api.schemas import ChatResponse
from app.config.settings import get_settings

logger = structlog.get_logger(__name__)

CORE_AGENT_URL = os.environ.get("CORE_AGENT_URL", "http://localhost:8000")


def _confirmation_blocks(confirmation_id: str, summary: str) -> list[dict]:
    return [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"This action needs your approval:\n{summary}"},
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Approve"},
                    "style": "primary",
                    "action_id": "approve_confirmation",
                    "value": confirmation_id,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Reject"},
                    "style": "danger",
                    "action_id": "reject_confirmation",
                    "value": confirmation_id,
                },
            ],
        },
    ]


def _post_chat(conversation_id: str, message: str) -> ChatResponse:
    response = httpx.post(
        f"{CORE_AGENT_URL}/chat",
        json={"conversation_id": conversation_id, "message": message},
        timeout=120.0,
    )
    response.raise_for_status()
    return ChatResponse(**response.json())


def _post_confirm(confirmation_id: str, approved: bool) -> ChatResponse:
    response = httpx.post(
        f"{CORE_AGENT_URL}/chat/confirm",
        json={"confirmation_id": confirmation_id, "approved": approved},
        timeout=120.0,
    )
    response.raise_for_status()
    return ChatResponse(**response.json())


def _describe_failure(exc: httpx.HTTPError, action: str) -> str:
    """httpx.HTTPStatusError subclasses httpx.HTTPError, so catching the base
    class alone would report a Core Agent that answered with a 500 as one that
    couldn't be reached at all -- which sent a real debugging session down the
    wrong path (a networking hunt for an expired OAuth token). Distinguish the
    cases so the message points at the actual failure.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        logger.error("core_agent_error_response", action=action, status=status, body=exc.response.text[:500])
        return (
            f"The Core Agent returned an error ({status}) {action}. "
            "It's reachable, so check its logs — `docker compose logs app`."
        )
    if isinstance(exc, httpx.TimeoutException):
        logger.error("core_agent_timeout", action=action, error=str(exc))
        return f"The Core Agent took too long to respond {action}. It may still be working — try again shortly."
    logger.error("core_agent_unreachable", action=action, error=str(exc))
    return f"Sorry, I couldn't reach the Core Agent {action}. Try again in a moment."


def _resolve_confirmation(body: dict, client, approved: bool) -> None:
    confirmation_id = body["actions"][0]["value"]
    channel_id = body["channel"]["id"]
    message_ts = body["message"]["ts"]

    try:
        result = _post_confirm(confirmation_id, approved)
        text = result.content or "Done."
    except httpx.HTTPError as exc:
        text = _describe_failure(exc, "resolving that approval")

    client.chat_update(channel=channel_id, ts=message_ts, text=text, blocks=[])


def build_app() -> App:
    settings = get_settings()
    app = App(token=settings.slack_bot_token)

    @app.event("message")
    def handle_message(event: dict, say) -> None:
        if event.get("channel_type") != "im" or event.get("bot_id") or event.get("subtype"):
            return
        text = (event.get("text") or "").strip()
        if not text:
            return

        try:
            result = _post_chat(event["channel"], text)
        except httpx.HTTPError as exc:
            say(_describe_failure(exc, "handling that message"))
            return

        if result.type == "confirmation_required":
            say(
                blocks=_confirmation_blocks(result.confirmation_id, result.summary or ""),
                text=result.summary or "This action needs your approval.",
            )
        else:
            say(result.content or "")

    @app.action("approve_confirmation")
    def handle_approve(ack, body, client) -> None:
        ack()
        _resolve_confirmation(body, client, approved=True)

    @app.action("reject_confirmation")
    def handle_reject(ack, body, client) -> None:
        ack()
        _resolve_confirmation(body, client, approved=False)

    return app


def main() -> None:
    settings = get_settings()
    SocketModeHandler(build_app(), settings.slack_app_token).start()


if __name__ == "__main__":
    main()
