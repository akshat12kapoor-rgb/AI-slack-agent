from datetime import datetime, timezone
from unittest.mock import MagicMock

from googleapiclient.errors import HttpError

from app.tools.calendar.providers.google_provider import GoogleCalendarProvider
from app.tools.calendar.schemas import CreateEventArgs, UpdateEventArgs


def make_provider(service: MagicMock) -> GoogleCalendarProvider:
    """Bypasses __init__ (which loads real OAuth credentials) so these tests only
    exercise the Event <-> Google-resource translation logic against a mocked service."""
    provider = object.__new__(GoogleCalendarProvider)
    provider._service = service
    return provider


def _not_found_error() -> HttpError:
    return HttpError(MagicMock(status=404), b"not found")


def test_list_events_maps_google_resources_to_events():
    service = MagicMock()
    service.events.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "abc123",
                "summary": "Standup",
                "start": {"dateTime": "2026-07-14T09:00:00+00:00"},
                "end": {"dateTime": "2026-07-14T09:30:00+00:00"},
                "description": "daily sync",
            },
            {
                "id": "cancelled1",
                "status": "cancelled",
                "start": {"dateTime": "2026-07-14T10:00:00+00:00"},
                "end": {"dateTime": "2026-07-14T10:30:00+00:00"},
            },
        ]
    }
    provider = make_provider(service)

    events = provider.list_events(
        datetime(2026, 7, 14, tzinfo=timezone.utc), datetime(2026, 7, 15, tzinfo=timezone.utc)
    )

    assert len(events) == 1
    assert events[0].id == "abc123"
    assert events[0].title == "Standup"
    assert events[0].description == "daily sync"


def test_list_events_handles_all_day_events():
    service = MagicMock()
    service.events.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "allday1",
                "summary": "Holiday",
                "start": {"date": "2026-07-14"},
                "end": {"date": "2026-07-15"},
            }
        ]
    }
    provider = make_provider(service)

    events = provider.list_events(
        datetime(2026, 7, 14, tzinfo=timezone.utc), datetime(2026, 7, 16, tzinfo=timezone.utc)
    )

    assert events[0].start == datetime(2026, 7, 14, tzinfo=timezone.utc)


def test_create_event_sends_correct_body_and_maps_result():
    service = MagicMock()
    service.events.return_value.insert.return_value.execute.return_value = {
        "id": "new1",
        "summary": "Dinner",
        "start": {"dateTime": "2026-07-14T18:00:00+00:00"},
        "end": {"dateTime": "2026-07-14T19:00:00+00:00"},
    }
    provider = make_provider(service)

    result = provider.create_event(
        CreateEventArgs(
            title="Dinner",
            start=datetime(2026, 7, 14, 18, 0, tzinfo=timezone.utc),
            end=datetime(2026, 7, 14, 19, 0, tzinfo=timezone.utc),
        )
    )

    _, kwargs = service.events.return_value.insert.call_args
    assert kwargs["body"]["summary"] == "Dinner"
    assert result.id == "new1"
    assert result.title == "Dinner"


def test_update_event_merges_fields_and_returns_event():
    service = MagicMock()
    service.events.return_value.get.return_value.execute.return_value = {
        "id": "ev1",
        "summary": "Draft",
        "start": {"dateTime": "2026-07-14T14:00:00+00:00"},
        "end": {"dateTime": "2026-07-14T15:00:00+00:00"},
    }
    service.events.return_value.update.return_value.execute.return_value = {
        "id": "ev1",
        "summary": "Final",
        "start": {"dateTime": "2026-07-14T14:00:00+00:00"},
        "end": {"dateTime": "2026-07-14T15:00:00+00:00"},
    }
    provider = make_provider(service)

    result = provider.update_event(UpdateEventArgs(event_id="ev1", title="Final"))

    assert result.title == "Final"
    _, kwargs = service.events.return_value.update.call_args
    assert kwargs["body"]["summary"] == "Final"


def test_update_unknown_event_returns_none():
    service = MagicMock()
    service.events.return_value.get.return_value.execute.side_effect = _not_found_error()
    provider = make_provider(service)

    assert provider.update_event(UpdateEventArgs(event_id="missing", title="X")) is None


def test_delete_event_returns_true_on_success():
    provider = make_provider(MagicMock())

    assert provider.delete_event("ev1") is True


def test_delete_unknown_event_returns_false():
    service = MagicMock()
    service.events.return_value.delete.return_value.execute.side_effect = _not_found_error()
    provider = make_provider(service)

    assert provider.delete_event("missing") is False
