from abc import ABC, abstractmethod
from datetime import datetime

from app.tools.calendar.schemas import CreateEventArgs, Event, UpdateEventArgs


class CalendarProvider(ABC):
    """Backing store for calendar data. Swap MockCalendarProvider for a
    GoogleCalendarProvider later without touching CalendarTool or the Core Agent."""

    @abstractmethod
    def list_events(self, start: datetime, end: datetime) -> list[Event]:
        raise NotImplementedError

    @abstractmethod
    def create_event(self, args: CreateEventArgs) -> Event:
        raise NotImplementedError

    @abstractmethod
    def update_event(self, args: UpdateEventArgs) -> Event | None:
        raise NotImplementedError

    @abstractmethod
    def delete_event(self, event_id: str) -> bool:
        raise NotImplementedError
