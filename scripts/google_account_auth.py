"""One-time Google OAuth consent flow, per account.

Run this on the host, not inside Docker — it needs a real browser and a real
localhost port to catch Google's redirect after you approve access.

Usage:
    python3 -m venv .oauth-venv
    .oauth-venv/bin/pip install google-auth-oauthlib google-api-python-client
    .oauth-venv/bin/python scripts/google_account_auth.py --account personal

The account id must already exist in config/accounts.json. One Google Cloud
OAuth client (secrets/credentials.json) is reused for every account — you
just sign into a different Google account in the browser each time you run
this for a new account. Requests one fixed scope set covering Calendar and
Gmail, so one consent per account covers every current and near-future tool.
Saves the resulting token to that account's configured token_path.
"""
import argparse
import json
import pathlib
from datetime import datetime, timezone

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
]
ROOT = pathlib.Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = ROOT / "secrets" / "credentials.json"
ACCOUNTS_CONFIG_PATH = ROOT / "config" / "accounts.json"


def _load_account(account_id: str) -> dict:
    data = json.loads(ACCOUNTS_CONFIG_PATH.read_text())
    for entry in data["accounts"]:
        if entry["id"] == account_id:
            return entry
    valid = ", ".join(entry["id"] for entry in data["accounts"]) or "(none configured)"
    raise SystemExit(
        f"Unknown account '{account_id}'. Add it to {ACCOUNTS_CONFIG_PATH} first. "
        f"Configured accounts: {valid}"
    )


def get_credentials(token_path: pathlib.Path) -> Credentials:
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path))

    # A still-valid (or refreshable) token is only good enough if it was actually
    # granted every scope we want now -- otherwise "valid" just means valid for
    # its old, narrower scope set, and silently reusing it would skip consent for
    # the new ones entirely (this bit us once already: re-running this script
    # against an already-Calendar-authorized account did nothing, because the old
    # calendar-only token was still valid).
    has_all_scopes = creds is not None and set(SCOPES).issubset(set(creds.scopes or []))

    if creds and creds.valid and has_all_scopes:
        return creds

    refreshed = False
    if creds and creds.expired and creds.refresh_token and has_all_scopes:
        try:
            creds.refresh(Request())
            refreshed = True
        except RefreshError:
            # The refresh token itself is dead (revoked, or -- common for an app
            # still in Google's "Testing" publishing status -- expired after 7
            # days), not just the short-lived access token. No amount of retrying
            # fixes that; fall through to full re-consent below instead of
            # crashing.
            print("Stored refresh token is no longer valid -- falling back to full re-consent.")

    if not refreshed:
        if not CREDENTIALS_PATH.exists():
            raise SystemExit(
                f"Missing {CREDENTIALS_PATH}. Copy your Google Cloud OAuth "
                "'Desktop app' credentials.json there first."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_PATH), SCOPES)
        creds = flow.run_local_server(port=0)

    token_path.write_text(creds.to_json())
    return creds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", required=True, help="Account id from config/accounts.json, e.g. 'personal'")
    args = parser.parse_args()

    account = _load_account(args.account)
    token_path = ROOT / account["token_path"]
    creds = get_credentials(token_path)
    print(f"[{account['id']}] Credentials saved to {token_path}\n")

    service = build("calendar", "v3", credentials=creds)
    now = datetime.now(timezone.utc).isoformat()
    events_result = (
        service.events()
        .list(calendarId="primary", timeMin=now, maxResults=5, singleEvents=True, orderBy="startTime")
        .execute()
    )
    events = events_result.get("items", [])

    if not events:
        print(f"Authenticated successfully as {account['email']}. No upcoming events found.")
        return

    print(f"Authenticated successfully as {account['email']}. Next events on this calendar:")
    for event in events:
        start = event["start"].get("dateTime", event["start"].get("date"))
        print(f"  - {start}: {event.get('summary', '(no title)')}")


if __name__ == "__main__":
    main()
