from unittest.mock import MagicMock, patch

import pytest
from google.auth.exceptions import RefreshError

from app.accounts.google_auth import GoogleAuthExpiredError, get_google_credentials
from app.accounts.models import Account


def test_refresh_failure_raises_actionable_error(tmp_path) -> None:
    account = Account(id="personal", label="P", email="a@b.c", token_path=str(tmp_path / "t.json"))
    creds = MagicMock(expired=True, refresh_token="r")
    creds.refresh.side_effect = RefreshError("invalid_grant")

    with patch("app.accounts.google_auth.Credentials.from_authorized_user_file", return_value=creds):
        with pytest.raises(GoogleAuthExpiredError, match="--account personal"):
            get_google_credentials(account)
