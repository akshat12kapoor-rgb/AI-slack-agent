from app.accounts.registry import get_account_registry
from app.config.settings import get_settings
from app.tools.gmail.providers.base import GmailProvider
from app.tools.gmail.providers.mock_provider import MockGmailProvider

_provider_cache: dict[str, GmailProvider] = {}


def get_gmail_provider(account_id: str) -> GmailProvider:
    """Resolves and caches a GmailProvider per account, lazily on first use.

    Unlike Calendar's single eager provider built at import time, Gmail is
    multi-account -- the concrete provider can only be known once a specific
    tool call names which account it's for. Building lazily also means the app
    doesn't need every configured account to have already completed OAuth
    consent just to boot; only the accounts actually used ever get touched.
    """
    if account_id not in _provider_cache:
        settings = get_settings()
        if settings.gmail_provider == "google":
            from app.tools.gmail.providers.google_provider import GoogleGmailProvider

            account = get_account_registry().get(account_id)
            _provider_cache[account_id] = GoogleGmailProvider(account)
        else:
            _provider_cache[account_id] = MockGmailProvider()
    return _provider_cache[account_id]
