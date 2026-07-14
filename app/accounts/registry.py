import json
from functools import lru_cache
from pathlib import Path

from app.accounts.models import Account
from app.config.settings import get_settings


class AccountRegistry:
    """Loads the configured accounts from a small JSON file (see config/accounts.json)
    and resolves them by id. Any capability that's account-scoped (Gmail now, Calendar
    later) depends on this instead of knowing anything about how accounts are stored.
    """

    def __init__(self, config_path: str):
        self._accounts = self._load(config_path)

    def _load(self, config_path: str) -> dict[str, Account]:
        data = json.loads(Path(config_path).read_text())
        return {entry["id"]: Account(**entry) for entry in data["accounts"]}

    def get(self, account_id: str) -> Account:
        if account_id not in self._accounts:
            valid = ", ".join(sorted(self._accounts)) or "(none configured)"
            raise ValueError(f"Unknown account '{account_id}'. Configured accounts: {valid}")
        return self._accounts[account_id]

    def all(self) -> list[Account]:
        return list(self._accounts.values())


@lru_cache
def get_account_registry() -> AccountRegistry:
    return AccountRegistry(get_settings().accounts_config_path)
