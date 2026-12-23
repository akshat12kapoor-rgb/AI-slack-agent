from app.tools.base import Tool


class WebTool(Tool):
    """Shared routing metadata and behavior for web-access tools."""

    category = "web"
    keywords = frozenset({"web", "browser", "page", "site", "url", "internet"})
    verbs = frozenset({"browse", "open", "read", "fetch", "visit"})
    entities = frozenset({"url", "page", "website", "site"})
