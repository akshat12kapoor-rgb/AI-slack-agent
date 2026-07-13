import os

import httpx
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from app.api.schemas import ChatResponse
from app.config.settings import get_settings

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


def _resolve_confirmation(body: dict, client, approved: bool) -> None:
    confirmation_id = body["actions"][0]["value"]
    channel_id = body["channel"]["id"]
    message_ts = body["message"]["ts"]

    try:
        result = _post_confirm(confirmation_id, approved)
        text = result.content or "Done."
    except httpx.HTTPError:
        text = "Sorry, I couldn't reach the Core Agent to resolve that."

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
        except httpx.HTTPError:
            say("Sorry, I couldn't reach the Core Agent just now. Try again in a moment.")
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
