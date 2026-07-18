from pydantic import BaseModel

from app.tools.gmail.base import GmailTool
from app.tools.gmail.provider_factory import get_gmail_provider
from app.tools.gmail.schemas import DraftReplyArgs, ForwardArgs, MutationResult


class DraftReplyTool(GmailTool):
    name = "gmail_draft_reply"
    description = (
        "Create a draft reply to an email (does not send it). Requires user confirmation "
        "before it takes effect."
    )
    input_schema = DraftReplyArgs
    requires_approval = True
    verbs = frozenset({"draft", "reply", "respond"})

    def execute(self, args: DraftReplyArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        original = provider.get_message(args.message_id)
        if original is None:
            raise ValueError(f"No email found with id {args.message_id}")

        subject = original.subject if original.subject.lower().startswith("re:") else f"Re: {original.subject}"
        return provider.create_draft(
            to=original.sender, subject=subject, body=args.body, in_reply_to=args.message_id
        )


class ForwardTool(GmailTool):
    name = "gmail_forward"
    description = "Forward an email to someone else, optionally with a note. Requires user confirmation before it takes effect."
    input_schema = ForwardArgs
    requires_approval = True
    verbs = frozenset({"forward"})

    def execute(self, args: ForwardArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        success = provider.forward(args.message_id, args.to, args.note)
        return MutationResult(success=success, message_id=args.message_id)


draft_reply_tool = DraftReplyTool()
forward_tool = ForwardTool()
