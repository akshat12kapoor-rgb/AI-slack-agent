import uuid
from datetime import datetime, timedelta, timezone

from app.tools.calendar.providers.base import CalendarProvider
from app.tools.calendar.schemas import CreateEventArgs, Event, UpdateEventArgs


def _seed_events() -> list[Event]:
    now = datetime.now(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)

    return [
        Event(
            id=str(uuid.uuid4()),
            title="Team Standup",
            start=today + timedelta(hours=9),
            end=today + timedelta(hours=9, minutes=30),
        ),
        Event(
            id=str(uuid.uuid4()),
            title="1:1 with Manager",
            start=today + timedelta(hours=14),
            end=today + timedelta(hours=15),
        ),
        Event(
            id=str(uuid.uuid4()),
            title="Product Sync",
            start=tomorrow + timedelta(hours=10),
            end=tomorrow + timedelta(hours=11),
        ),
        Event(
            id=str(uuid.uuid4()),
            title="Dentist",
            start=tomorrow + timedelta(hours=16),
            end=tomorrow + timedelta(hours=16, minutes=30),
        ),
    ]


class MockCalendarProvider(CalendarProvider):
    """In-memory calendar seeded with fake events. Good enough to exercise the
    full agent loop before real Google Calendar OAuth credentials exist."""

    def __init__(self, initial_events: list[Event] | None = None):
        self._events: dict[str, Event] = {
            e.id: e for e in (initial_events if initial_events is not None else _seed_events())
        }

    def list_events(self, start: datetime, end: datetime) -> list[Event]:
        return sorted(
            (e for e in self._events.values() if e.start < end and e.end > start),
            key=lambda e: e.start,
        )

    def create_event(self, args: CreateEventArgs) -> Event:
        event = Event(
            id=str(uuid.uuid4()),
            title=args.title,
            start=args.start,
            end=args.end,
            description=args.description,
        )
        self._events[event.id] = event
        return event

    def update_event(self, args: UpdateEventArgs) -> Event | None:
        existing = self._events.get(args.event_id)
        if existing is None:
            return None
        updated = existing.model_copy(
            update={k: v for k, v in args.model_dump(exclude={"event_id"}).items() if v is not None}
        )
        self._events[updated.id] = updated
        return updated

    def delete_event(self, event_id: str) -> bool:
        return self._events.pop(event_id, None) is not None
