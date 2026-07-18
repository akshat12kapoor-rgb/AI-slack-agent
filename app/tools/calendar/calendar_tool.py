from pydantic import BaseModel

from app.config.settings import get_settings
from app.tools.base import Tool
from app.tools.calendar.providers.base import CalendarProvider
from app.tools.calendar.providers.mock_provider import MockCalendarProvider
from app.tools.calendar.schemas import (
    CreateEventArgs,
    DeleteEventArgs,
    DeleteResult,
    EventList,
    EventResult,
    ListEventsArgs,
    UpdateEventArgs,
)


class CalendarTool(Tool):
    """Shared routing metadata for every Calendar tool, same pattern as GmailTool --
    declared once here, inherited for free by each concrete tool below."""

    category = "calendar"
    keywords = frozenset({"calendar", "event", "meeting", "schedule"})


class ListEventsTool(CalendarTool):
    name = "list_events"
    description = "List calendar events that fall within a given time range."
    input_schema = ListEventsArgs
    requires_approval = False
    verbs = frozenset({"list", "check", "show"})

    def __init__(self, provider: CalendarProvider):
        self._provider = provider

    def execute(self, args: ListEventsArgs) -> BaseModel:
        events = self._provider.list_events(args.start, args.end)
        return EventList(events=events)


class CreateEventTool(CalendarTool):
    name = "create_event"
    description = "Create a new calendar event. Requires user confirmation before it takes effect."
    input_schema = CreateEventArgs
    requires_approval = True
    verbs = frozenset({"create", "schedule", "add", "book"})

    def __init__(self, provider: CalendarProvider):
        self._provider = provider

    def execute(self, args: CreateEventArgs) -> BaseModel:
        return EventResult(event=self._provider.create_event(args))


class UpdateEventTool(CalendarTool):
    name = "update_event"
    description = (
        "Update an existing calendar event (e.g. move its time). "
        "Requires user confirmation before it takes effect."
    )
    input_schema = UpdateEventArgs
    requires_approval = True
    verbs = frozenset({"update", "move", "reschedule", "change"})

    def __init__(self, provider: CalendarProvider):
        self._provider = provider

    def execute(self, args: UpdateEventArgs) -> BaseModel:
        event = self._provider.update_event(args)
        if event is None:
            raise ValueError(f"No event found with id {args.event_id}")
        return EventResult(event=event)


class DeleteEventTool(CalendarTool):
    name = "delete_event"
    description = "Delete a calendar event. Requires user confirmation before it takes effect."
    input_schema = DeleteEventArgs
    requires_approval = True
    verbs = frozenset({"delete", "cancel", "remove"})

    def __init__(self, provider: CalendarProvider):
        self._provider = provider

    def execute(self, args: DeleteEventArgs) -> BaseModel:
        deleted = self._provider.delete_event(args.event_id)
        return DeleteResult(deleted=deleted, event_id=args.event_id)


def _build_provider() -> CalendarProvider:
    settings = get_settings()
    if settings.calendar_provider == "google":
        from app.accounts.registry import get_account_registry
        from app.tools.calendar.providers.google_provider import GoogleCalendarProvider

        account = get_account_registry().get(settings.default_account)
        return GoogleCalendarProvider(account)
    return MockCalendarProvider()


_provider = _build_provider()

list_events_tool = ListEventsTool(_provider)
create_event_tool = CreateEventTool(_provider)
update_event_tool = UpdateEventTool(_provider)
delete_event_tool = DeleteEventTool(_provider)
