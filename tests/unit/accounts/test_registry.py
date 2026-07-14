import json

import pytest

from app.accounts.registry import AccountRegistry


@pytest.fixture
def config_path(tmp_path):
    path = tmp_path / "accounts.json"
    path.write_text(
        json.dumps(
            {
                "accounts": [
                    {
                        "id": "personal",
                        "label": "Personal",
                        "email": "me@gmail.com",
                        "token_path": "secrets/personal_token.json",
                    },
                    {
                        "id": "work",
                        "label": "Work",
                        "email": "me@company.com",
                        "token_path": "secrets/work_token.json",
                    },
                ]
            }
        )
    )
    return str(path)


def test_get_returns_configured_account(config_path):
    registry = AccountRegistry(config_path)

    account = registry.get("personal")

    assert account.id == "personal"
    assert account.email == "me@gmail.com"
    assert account.token_path == "secrets/personal_token.json"


def test_all_returns_every_configured_account(config_path):
    registry = AccountRegistry(config_path)

    ids = {account.id for account in registry.all()}

    assert ids == {"personal", "work"}


def test_get_unknown_account_raises_with_valid_ids_listed(config_path):
    registry = AccountRegistry(config_path)

    with pytest.raises(ValueError, match="personal.*work|work.*personal"):
        registry.get("university")
