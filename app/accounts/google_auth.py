from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.accounts.models import Account

# One fixed scope union, requested for every account regardless of which
# capabilities are wired up yet — one consent per account covers Calendar and
# every current/near-future Gmail tool, so adding a new Tool never means asking
# the user to re-authorize an account they've already connected.
SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
]


class GoogleAuthExpiredError(RuntimeError):
    """The account's refresh token is no longer valid; only re-consent fixes it."""


def get_google_credentials(account: Account) -> Credentials:
    """Loads, refreshes, and re-persists this account's OAuth token. Shared by every
    Google-backed provider (Calendar, Gmail, ...) so this logic exists exactly once.

    Deliberately does NOT pass SCOPES here — that list is only for the interactive
    consent flow (scripts/google_account_auth.py) to request when minting a token.
    Refreshing must use whatever scopes were actually granted for this specific
    token (recorded in the file itself), or Google rejects the refresh outright with
    invalid_scope for any account whose token predates a newer scope being added here.
    """
    token_path = Path(account.token_path)
    creds = Credentials.from_authorized_user_file(str(token_path))
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            raise GoogleAuthExpiredError(
                f"Google authorization for account '{account.id}' has expired or been "
                f"revoked ({exc}). Re-run: scripts/google_account_auth.py --account {account.id}"
            ) from exc
        token_path.write_text(creds.to_json())
    return creds
