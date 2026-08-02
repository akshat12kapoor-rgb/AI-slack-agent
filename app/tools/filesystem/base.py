from app.tools.base import Tool
from app.tools.workspace import describe_workspace_for_tools


class FilesystemTool(Tool):
    """Shared routing metadata for every Filesystem tool, same pattern as
    GmailTool/CalendarTool -- declared once here, inherited for free by each
    concrete tool below.
    """

    category = "filesystem"
    keywords = frozenset({"file", "directory", "folder", "filesystem"})

    def to_ollama_schema(self) -> dict:
        """Appends the live workspace root to the description the model actually
        reads when constructing arguments.

        The static description can only say "within a configured workspace root"
        -- it cannot know what the root is. Without the concrete path here the
        model guessed '.', '~', and 'Desktop', and every call failed the sandbox
        check (observed live twice). Computed per call rather than baked in at
        import so it tracks configuration changes.
        """
        schema = super().to_ollama_schema()
        schema["function"]["description"] += " " + describe_workspace_for_tools()
        return schema
