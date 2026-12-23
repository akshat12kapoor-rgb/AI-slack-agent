from datetime import datetime, timedelta, timezone

import pytest

from app.tools.calendar.calendar_tool import (
    CreateEventTool,
    DeleteEventTool,
    ListEventsTool,
    UpdateEventTool,
)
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


@pytest.fixture
def provider() -> MockCalendarProvider:
    return MockCalendarProvider()


def test_list_events_returns_only_events_in_range(provider: MockCalendarProvider) -> None:
    tool = ListEventsTool(provider)
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    result = tool.execute(ListEventsArgs(start=today_start, end=today_start + timedelta(days=1)))

    assert isinstance(result, EventList)
    titles = {e.title for e in result.events}
    assert titles == {"Team Standup", "1:1 with Manager"}


def test_create_event_persists_to_provider(provider: MockCalendarProvider) -> None:
    tool = CreateEventTool(provider)
    start = datetime.now(timezone.utc) + timedelta(days=2)

    result = tool.execute(
        CreateEventArgs(title="Dinner with Alex", start=start, end=start + timedelta(hours=1))
    )

    assert isinstance(result, EventResult)
    assert result.event.title == "Dinner with Alex"
    assert result.event.id in [e.id for e in provider.list_events(start - timedelta(hours=1), start + timedelta(hours=2))]


def test_update_event_changes_fields(provider: MockCalendarProvider) -> None:
    create_tool = CreateEventTool(provider)
    update_tool = UpdateEventTool(provider)
    start = datetime.now(timezone.utc) + timedelta(days=2)
    created = create_tool.execute(
        CreateEventArgs(title="Draft Title", start=start, end=start + timedelta(hours=1))
    ).event

    result = update_tool.execute(UpdateEventArgs(event_id=created.id, title="Final Title"))

    assert isinstance(result, EventResult)
    assert result.event.title == "Final Title"
    assert result.event.start == created.start


def test_update_unknown_event_raises(provider: MockCalendarProvider) -> None:
    update_tool = UpdateEventTool(provider)
    with pytest.raises(ValueError):
        update_tool.execute(UpdateEventArgs(event_id="does-not-exist", title="X"))


def test_delete_event_removes_it(provider: MockCalendarProvider) -> None:
    create_tool = CreateEventTool(provider)
    delete_tool = DeleteEventTool(provider)
    start = datetime.now(timezone.utc) + timedelta(days=2)
    created = create_tool.execute(
        CreateEventArgs(title="Temp Event", start=start, end=start + timedelta(hours=1))
    ).event

    result = delete_tool.execute(DeleteEventArgs(event_id=created.id))

    assert isinstance(result, DeleteResult)
    assert result.deleted is True
    assert created.id not in [e.id for e in provider.list_events(start - timedelta(hours=1), start + timedelta(hours=2))]


def test_delete_unknown_event_returns_false(provider: MockCalendarProvider) -> None:
    delete_tool = DeleteEventTool(provider)
    result = delete_tool.execute(DeleteEventArgs(event_id="does-not-exist"))
    assert result.deleted is False


def test_lazy_provider_defers_build_and_retries_after_failure() -> None:
    from app.tools.calendar.calendar_tool import LazyCalendarProvider

    attempts = []

    def factory():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("token expired")
        return MockCalendarProvider()

    lazy = LazyCalendarProvider(factory)
    assert attempts == []  # constructing never touches credentials

    now = datetime.now(timezone.utc)
    with pytest.raises(RuntimeError):
        lazy.list_events(now, now + timedelta(hours=1))

    # Query a week out. MockCalendarProvider seeds events for today and tomorrow
    # only, so [] here means the call reached a provider -- not that the clock
    # happened to miss the seeds. Asserting [] on the next hour made this test
    # fail whenever it ran near the seeded 09:00 standup or 14:00 1:1.
    quiet_start = now + timedelta(days=7)
    quiet_end = quiet_start + timedelta(hours=1)

    assert lazy.list_events(quiet_start, quiet_end) == []  # recovered, no restart
    lazy.list_events(quiet_start, quiet_end)
    assert len(attempts) == 2  # success is cached
