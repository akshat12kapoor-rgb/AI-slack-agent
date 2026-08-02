from app.tools.base import Tool
from app.tools.workspace import describe_workspace_for_tools


class GitTool(Tool):
    """Shared routing metadata for every Git tool, same pattern as
    GmailTool/CalendarTool/FilesystemTool."""

    category = "git"
    keywords = frozenset({"git", "repository", "repo", "commit"})

    def to_ollama_schema(self) -> dict:
        """See FilesystemTool.to_ollama_schema -- same reasoning: repo_path has
        the same guessing failure mode as any other path argument."""
        schema = super().to_ollama_schema()
        schema["function"]["description"] += " " + describe_workspace_for_tools()
        return schema
