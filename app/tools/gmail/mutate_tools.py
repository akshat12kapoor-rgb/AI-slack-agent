from pydantic import BaseModel

from app.tools.gmail.base import GmailTool
from app.tools.gmail.provider_factory import get_gmail_provider
from app.tools.gmail.schemas import ArchiveArgs, DeleteEmailArgs, LabelArgs, MarkReadArgs, MutationResult


class ArchiveTool(GmailTool):
    name = "gmail_archive"
    description = "Archive an email (remove it from the inbox). Requires user confirmation before it takes effect."
    input_schema = ArchiveArgs
    requires_approval = True
    verbs = frozenset({"archive"})

    def execute(self, args: ArchiveArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        return MutationResult(success=provider.archive(args.message_id), message_id=args.message_id)


class MarkReadTool(GmailTool):
    name = "gmail_mark_read"
    description = "Mark an email as read or unread. Requires user confirmation before it takes effect."
    input_schema = MarkReadArgs
    requires_approval = True
    keywords = GmailTool.keywords | {"unread"}
    verbs = frozenset({"mark"})

    def execute(self, args: MarkReadArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        success = provider.mark_read(args.message_id, args.read)
        return MutationResult(success=success, message_id=args.message_id)


class AddLabelTool(GmailTool):
    name = "gmail_add_label"
    description = "Add a label to an email. Requires user confirmation before it takes effect."
    input_schema = LabelArgs
    requires_approval = True
    verbs = frozenset({"label", "add", "tag"})
    entities = frozenset({"label"})

    def execute(self, args: LabelArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        success = provider.add_label(args.message_id, args.label)
        return MutationResult(success=success, message_id=args.message_id)


class RemoveLabelTool(GmailTool):
    name = "gmail_remove_label"
    description = "Remove a label from an email. Requires user confirmation before it takes effect."
    input_schema = LabelArgs
    requires_approval = True
    verbs = frozenset({"label", "remove", "untag"})
    entities = frozenset({"label"})

    def execute(self, args: LabelArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        success = provider.remove_label(args.message_id, args.label)
        return MutationResult(success=success, message_id=args.message_id)


class DeleteEmailTool(GmailTool):
    name = "gmail_delete"
    description = (
        "Delete an email (moves it to Trash, recoverable for 30 days -- not permanent "
        "erasure). Requires user confirmation before it takes effect."
    )
    input_schema = DeleteEmailArgs
    requires_approval = True
    verbs = frozenset({"delete", "remove"})

    def execute(self, args: DeleteEmailArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        return MutationResult(success=provider.delete(args.message_id), message_id=args.message_id)


archive_tool = ArchiveTool()
mark_read_tool = MarkReadTool()
add_label_tool = AddLabelTool()
remove_label_tool = RemoveLabelTool()
delete_email_tool = DeleteEmailTool()
