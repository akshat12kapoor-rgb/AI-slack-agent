import re

from pydantic import BaseModel


class UnsubscribeTarget(BaseModel):
    kind: str  # "url" or "mailto"
    value: str
    one_click: bool = False


def _header(headers: dict[str, str], name: str) -> str | None:
    """Case-insensitive header lookup — mail servers don't all agree on casing
    for these, even though "List-Unsubscribe" etc. is the conventional form."""
    name_lower = name.lower()
    for key, value in headers.items():
        if key.lower() == name_lower:
            return value
    return None


def is_newsletter(headers: dict[str, str]) -> bool:
    """RFC 2369's List-Unsubscribe / List-Id headers are the standard bulk-mail
    signal — deliberately not guessing from sender address patterns, which is
    far less reliable (plenty of newsletters send from perfectly normal-looking
    addresses, and plenty of normal senders use "noreply@")."""
    return _header(headers, "List-Unsubscribe") is not None or _header(headers, "List-Id") is not None


def extract_unsubscribe_target(headers: dict[str, str]) -> UnsubscribeTarget | None:
    """Parses List-Unsubscribe (a comma-separated list of <mailto:...> and/or
    <https://...> targets) plus List-Unsubscribe-Post (RFC 8058 one-click
    unsubscribe). Prefers the HTTPS target when both are present, since one-click
    unsubscribe only applies to it."""
    raw = _header(headers, "List-Unsubscribe")
    if not raw:
        return None

    post = _header(headers, "List-Unsubscribe-Post") or ""
    one_click = "one-click" in post.lower()

    urls = re.findall(r"<(https?://[^>]+)>", raw)
    if urls:
        return UnsubscribeTarget(kind="url", value=urls[0], one_click=one_click)

    mailtos = re.findall(r"<mailto:([^>]+)>", raw)
    if mailtos:
        return UnsubscribeTarget(kind="mailto", value=mailtos[0], one_click=False)

    return None
