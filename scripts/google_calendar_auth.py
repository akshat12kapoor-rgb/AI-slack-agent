"""One-time Google Calendar OAuth consent flow.

Run this on the host, not inside Docker — it needs a real browser and a real
localhost port to catch Google's redirect after you approve access.

Usage:
    python3 -m venv .oauth-venv
    .oauth-venv/bin/pip install google-auth-oauthlib google-api-python-client
    .oauth-venv/bin/python scripts/google_calendar_auth.py

Saves the resulting token to secrets/token.json, which the app container reads
at runtime (see app/tools/calendar/providers/google_provider.py).
"""
import pathlib
from datetime import datetime, timezone

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
ROOT = pathlib.Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = ROOT / "secrets" / "credentials.json"
TOKEN_PATH = ROOT / "secrets" / "token.json"


def get_credentials():
    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        if not CREDENTIALS_PATH.exists():
            raise SystemExit(
                f"Missing {CREDENTIALS_PATH}. Copy your Google Cloud OAuth "
                "'Desktop app' credentials.json there first."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_PATH), SCOPES)
        creds = flow.run_local_server(port=0)

    TOKEN_PATH.write_text(creds.to_json())
    return creds


def main():
    creds = get_credentials()
    print(f"Credentials saved to {TOKEN_PATH}\n")

    service = build("calendar", "v3", credentials=creds)
    now = datetime.now(timezone.utc).isoformat()
    events_result = (
        service.events()
        .list(calendarId="primary", timeMin=now, maxResults=5, singleEvents=True, orderBy="startTime")
        .execute()
    )
    events = events_result.get("items", [])

    if not events:
        print("Authenticated successfully. No upcoming events found on your primary calendar.")
        return

    print("Authenticated successfully. Next events on your primary calendar:")
    for event in events:
        start = event["start"].get("dateTime", event["start"].get("date"))
        print(f"  - {start}: {event.get('summary', '(no title)')}")


if __name__ == "__main__":
    main()
