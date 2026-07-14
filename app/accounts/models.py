from pydantic import BaseModel


class Account(BaseModel):
    """A single connected account (currently always Google), identified by a short
    slug (e.g. "personal") that Tools accept as an input field. Shared across every
    capability that needs Google credentials (Calendar, Gmail, ...) so a user only
    ever authorizes each real-world account once, not once per capability.
    """

    id: str
    label: str
    email: str
    token_path: str
