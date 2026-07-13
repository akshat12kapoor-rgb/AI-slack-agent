from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.tools.calendar.providers.base import CalendarProvider
from app.tools.calendar.schemas import CreateEventArgs, Event, UpdateEventArgs

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
CALENDAR_ID = "primary"


def _parse_event_time(node: dict) -> datetime:
    if "dateTime" in node:
        return datetime.fromisoformat(node["dateTime"])
    return datetime.fromisoformat(node["date"]).replace(tzinfo=timezone.utc)


def _to_event(item: dict) -> Event:
    return Event(
        id=item["id"],
        title=item.get("summary", "(no title)"),
        start=_parse_event_time(item["start"]),
        end=_parse_event_time(item["end"]),
        description=item.get("description"),
    )


class GoogleCalendarProvider(CalendarProvider):
    """Real Google Calendar backend, behind the same CalendarProvider interface
    MockCalendarProvider implements. Operates on the user's primary calendar.

    Expects an already-authorized token file (see scripts/google_calendar_auth.py)
    at token_path — this class only refreshes an existing token, it never runs
    the interactive consent flow itself.
    """

    def __init__(self, token_path: str):
        self._token_path = Path(token_path)
        creds = Credentials.from_authorized_user_file(str(self._token_path), SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self._token_path.write_text(creds.to_json())
        self._service = build("calendar", "v3", credentials=creds, cache_discovery=False)

    def list_events(self, start: datetime, end: datetime) -> list[Event]:
        response = (
            self._service.events()
            .list(
                calendarId=CALENDAR_ID,
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        return [
            _to_event(item)
            for item in response.get("items", [])
            if item.get("status") != "cancelled"
        ]

    def create_event(self, args: CreateEventArgs) -> Event:
        body = {
            "summary": args.title,
            "description": args.description,
            "start": {"dateTime": args.start.isoformat()},
            "end": {"dateTime": args.end.isoformat()},
        }
        result = self._service.events().insert(calendarId=CALENDAR_ID, body=body).execute()
        return _to_event(result)

    def update_event(self, args: UpdateEventArgs) -> Event | None:
        try:
            existing = self._service.events().get(calendarId=CALENDAR_ID, eventId=args.event_id).execute()
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise

        if args.title is not None:
            existing["summary"] = args.title
        if args.description is not None:
            existing["description"] = args.description
        if args.start is not None:
            existing["start"] = {"dateTime": args.start.isoformat()}
        if args.end is not None:
            existing["end"] = {"dateTime": args.end.isoformat()}

        updated = (
            self._service.events()
            .update(calendarId=CALENDAR_ID, eventId=args.event_id, body=existing)
            .execute()
        )
        return _to_event(updated)

    def delete_event(self, event_id: str) -> bool:
        try:
            self._service.events().delete(calendarId=CALENDAR_ID, eventId=event_id).execute()
            return True
        except HttpError as exc:
            if exc.resp.status == 404:
                return False
            raise
