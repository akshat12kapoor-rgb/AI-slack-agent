from app.tools.base import Tool


class FilesystemTool(Tool):
    """Shared routing metadata for every Filesystem tool, same pattern as
    GmailTool/CalendarTool -- declared once here, inherited for free by each
    concrete tool below."""

    category = "filesystem"
    keywords = frozenset({"file", "directory", "folder", "filesystem"})
