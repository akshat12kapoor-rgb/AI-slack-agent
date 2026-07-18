from app.tools.base import Tool


class GmailTool(Tool):
    """Shared routing metadata for every Gmail tool, declared once here instead of
    repeated on each of the ~20 concrete tool classes -- they inherit category/
    keywords for free via ordinary Python attribute lookup and only add their own
    small delta (verbs/entities specific to that operation).
    """

    category = "gmail"
    keywords = frozenset({"email", "gmail", "inbox", "message", "mail"})
