import httpx
from pydantic import BaseModel

from app.tools.gmail.base import GmailTool
from app.tools.gmail.newsletter import extract_unsubscribe_target
from app.tools.gmail.provider_factory import get_gmail_provider
from app.tools.gmail.providers.base import GmailProvider
from app.tools.gmail.schemas import BulkMutationResult, BulkUnsubscribeArgs, MutationResult, UnsubscribeArgs


def _unsubscribe_one(provider: GmailProvider, message_id: str) -> bool:
    headers = provider.get_headers(message_id)
    target = extract_unsubscribe_target(headers)
    if target is None:
        return False

    if target.kind == "mailto":
        return provider.send_email(to=target.value, subject="unsubscribe", body="unsubscribe")

    # HTTPS target: POST per RFC 8058 when one-click is advertised, otherwise a plain
    # GET (many real-world unsubscribe links work this way even without formal
    # one-click support). Only ever hits the exact URL parsed from this message's own
    # headers, with a short timeout and no credentials/cookies attached -- worst case
    # is an unwanted request, not a credential leak.
    try:
        if target.one_click:
            response = httpx.post(target.value, data={"List-Unsubscribe": "One-Click"}, timeout=10.0)
        else:
            response = httpx.get(target.value, timeout=10.0)
        return response.status_code < 400
    except httpx.HTTPError:
        return False


class UnsubscribeTool(GmailTool):
    name = "gmail_unsubscribe"
    description = (
        "Unsubscribe from a single newsletter/mailing list using the email's "
        "List-Unsubscribe header. Requires user confirmation before it takes effect."
    )
    input_schema = UnsubscribeArgs
    requires_approval = True
    verbs = frozenset({"unsubscribe"})
    entities = frozenset({"newsletter", "subscription"})

    def execute(self, args: UnsubscribeArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        success = _unsubscribe_one(provider, args.message_id)
        return MutationResult(success=success, message_id=args.message_id)


class BulkUnsubscribeTool(GmailTool):
    name = "gmail_bulk_unsubscribe"
    description = (
        "Unsubscribe from multiple newsletters/mailing lists at once. Requires user "
        "confirmation before it takes effect."
    )
    input_schema = BulkUnsubscribeArgs
    requires_approval = True
    verbs = frozenset({"unsubscribe"})
    entities = frozenset({"newsletter", "subscription", "bulk"})

    def execute(self, args: BulkUnsubscribeArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        results = [
            MutationResult(success=_unsubscribe_one(provider, message_id), message_id=message_id)
            for message_id in args.message_ids
        ]
        return BulkMutationResult(results=results)


unsubscribe_tool = UnsubscribeTool()
bulk_unsubscribe_tool = BulkUnsubscribeTool()
