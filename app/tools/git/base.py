from app.tools.base import Tool


class GitTool(Tool):
    """Shared routing metadata for every Git tool, same pattern as
    GmailTool/CalendarTool/FilesystemTool."""

    category = "git"
    keywords = frozenset({"git", "repository", "repo", "commit"})
