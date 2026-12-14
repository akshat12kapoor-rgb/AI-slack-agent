import os
from datetime import datetime, timedelta, timezone

import httpx
import structlog
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from app.accounts.google_auth import GoogleAuthExpiredError, get_google_credentials
from app.accounts.registry import get_account_registry
from app.api.schemas import ChatResponse
from app.config.settings import get_settings, set_active_llm_provider
from app.llm.usage import LLMUsageTracker, format_provider_status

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
    """Surface the real cause to the user instead of collapsing everything to a generic 500."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        body = exc.response.text[:500]
        try:
            payload = exc.response.json()
            detail = payload.get("detail") if isinstance(payload, dict) else None
        except ValueError:
            detail = None

        if isinstance(detail, str) and detail.strip():
            logger.error("core_agent_error_response", action=action, status=status, detail=detail)
            return detail

        logger.error("core_agent_error_response", action=action, status=status, body=body)
        return (
            f"The Core Agent returned an error ({status}) {action}. "
            "It's reachable, so check its logs — `docker compose logs app`."
        )
    if isinstance(exc, httpx.TimeoutException):
        logger.error("core_agent_timeout", action=action, error=str(exc))
        return f"The Core Agent took too long to respond {action}. It may still be working — try again shortly."
    logger.error("core_agent_unreachable", action=action, error=str(exc))
    return f"Sorry, I couldn't reach the Core Agent {action}. Try again in a moment."


def _warn_about_expiring_google_credentials(client) -> None:
    settings = get_settings()
    warning_days = max(settings.google_token_warning_days, 1)
    cutoff = datetime.now(timezone.utc) + timedelta(days=warning_days)
    registry = get_account_registry()
    for account in registry.all():
        try:
            creds = get_google_credentials(account)
            expiry = creds.expiry
            if expiry and expiry <= cutoff:
                client.chat_postMessage(
                    channel=settings.slack_alert_channel,
                    text=(
                        f"Google token warning for {account.email}: it will expire at {expiry.isoformat()} "
                        f"and may stop the agent from reading mail or calendar events soon."
                    ),
                )
        except GoogleAuthExpiredError as exc:
            if settings.slack_alert_channel:
                client.chat_postMessage(
                    channel=settings.slack_alert_channel,
                    text=f"Google credentials are expired for {account.email}: {exc}",
                )
        except Exception:  # pragma: no cover - best-effort warning only
            logger.warning("google_token_warning_check_failed", account_id=account.id)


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
    try:
        _warn_about_expiring_google_credentials(app.client)
    except Exception:  # pragma: no cover - startup warning is best-effort
        logger.warning("slack_warning_check_failed")

    @app.event("message")
    def handle_message(event: dict, say) -> None:
        if event.get("channel_type") != "im" or event.get("bot_id") or event.get("subtype"):
            return
        text = (event.get("text") or "").strip()
        if not text:
            return

        lowered = text.lower()
        if lowered in {"provider", "llm", "status", "usage", "quota"}:
            say(format_provider_status(LLMUsageTracker(), get_settings().llm_provider))
            return
        if lowered.startswith("provider ") or lowered.startswith("llm "):
            parts = text.split()
            if len(parts) >= 2 and parts[1].lower() in {"status", "usage", "quota"}:
                say(format_provider_status(LLMUsageTracker(), get_settings().llm_provider))
                return
            if len(parts) >= 2:
                try:
                    settings = set_active_llm_provider(parts[1])
                    say(f"LLM provider switched to {settings.llm_provider}")
                    return
                except ValueError as exc:
                    say(str(exc))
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
