from datetime import datetime

from pydantic import BaseModel, Field


class Event(BaseModel):
    id: str
    title: str
    start: datetime
    end: datetime
    description: str | None = None


class ListEventsArgs(BaseModel):
    start: datetime = Field(description="Start of the time range to search, ISO 8601")
    end: datetime = Field(description="End of the time range to search, ISO 8601")


class CreateEventArgs(BaseModel):
    title: str = Field(description="Short title of the event")
    start: datetime = Field(description="Event start time, ISO 8601")
    end: datetime = Field(description="Event end time, ISO 8601")
    description: str | None = None


class UpdateEventArgs(BaseModel):
    event_id: str = Field(description="ID of the event to update, from a prior list_events call")
    title: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    description: str | None = None


class DeleteEventArgs(BaseModel):
    event_id: str = Field(description="ID of the event to delete, from a prior list_events call")


class EventList(BaseModel):
    events: list[Event]


class EventResult(BaseModel):
    event: Event


class DeleteResult(BaseModel):
    deleted: bool
    event_id: str
