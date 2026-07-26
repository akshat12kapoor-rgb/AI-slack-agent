from pydantic import BaseModel

from app.config.settings import get_settings
from app.tools.filesystem.base import FilesystemTool
from app.tools.filesystem.providers.base import FilesystemProvider
from app.tools.filesystem.providers.local_provider import LocalFilesystemProvider
from app.tools.filesystem.schemas import (
    CreateFileArgs,
    DirectoryListing,
    FileContent,
    FileMatchList,
    ListDirectoryArgs,
    ReadFileArgs,
    SearchFilesArgs,
    SearchTextArgs,
    TextMatchList,
    WriteFileArgs,
    WriteResult,
)


def _build_provider() -> FilesystemProvider:
    return LocalFilesystemProvider(get_settings().workspace_roots)


class ReadFileTool(FilesystemTool):
    name = "read_file"
    description = "Read the full contents of a file within a configured workspace root."
    input_schema = ReadFileArgs
    requires_approval = False
    verbs = frozenset({"read", "open", "view"})

    def __init__(self, provider: FilesystemProvider):
        self._provider = provider

    def execute(self, args: ReadFileArgs) -> BaseModel:
        return FileContent(path=args.path, content=self._provider.read_file(args.path))


class WriteFileTool(FilesystemTool):
    name = "write_file"
    description = (
        "Overwrite an existing file's content. Fails if the file doesn't exist -- "
        "use create_file for a new file. Requires user confirmation before it takes effect."
    )
    input_schema = WriteFileArgs
    requires_approval = True
    verbs = frozenset({"write", "update", "edit", "modify"})

    def __init__(self, provider: FilesystemProvider):
        self._provider = provider

    def execute(self, args: WriteFileArgs) -> BaseModel:
        bytes_written = self._provider.write_file(args.path, args.content)
        return WriteResult(path=args.path, bytes_written=bytes_written)


class CreateFileTool(FilesystemTool):
    name = "create_file"
    description = (
        "Create a new file. Fails if a file already exists at that path -- use "
        "write_file to modify an existing one. Requires user confirmation before it takes effect."
    )
    input_schema = CreateFileArgs
    requires_approval = True
    verbs = frozenset({"create", "new"})

    def __init__(self, provider: FilesystemProvider):
        self._provider = provider

    def execute(self, args: CreateFileArgs) -> BaseModel:
        bytes_written = self._provider.create_file(args.path, args.content)
        return WriteResult(path=args.path, bytes_written=bytes_written)


class ListDirectoryTool(FilesystemTool):
    name = "list_directory"
    description = "List the files and subdirectories inside a directory."
    input_schema = ListDirectoryArgs
    requires_approval = False
    verbs = frozenset({"list", "show"})
    entities = frozenset({"directory", "folder"})

    def __init__(self, provider: FilesystemProvider):
        self._provider = provider

    def execute(self, args: ListDirectoryArgs) -> BaseModel:
        return DirectoryListing(path=args.path, entries=self._provider.list_directory(args.path))


class SearchFilesTool(FilesystemTool):
    name = "search_files"
    description = "Find files under a directory matching a glob pattern (e.g. '*.py', '**/*.md')."
    input_schema = SearchFilesArgs
    requires_approval = False
    verbs = frozenset({"find", "search"})
    entities = frozenset({"filename"})

    def __init__(self, provider: FilesystemProvider):
        self._provider = provider

    def execute(self, args: SearchFilesArgs) -> BaseModel:
        return FileMatchList(paths=self._provider.search_files(args.root, args.pattern))


class SearchTextTool(FilesystemTool):
    name = "search_text"
    description = "Search file contents under a directory for a plain-text substring."
    input_schema = SearchTextArgs
    requires_approval = False
    verbs = frozenset({"find", "search", "grep"})
    entities = frozenset({"text", "content", "code"})

    def __init__(self, provider: FilesystemProvider):
        self._provider = provider

    def execute(self, args: SearchTextArgs) -> BaseModel:
        return TextMatchList(matches=self._provider.search_text(args.root, args.query, args.max_results))


_provider = _build_provider()

read_file_tool = ReadFileTool(_provider)
write_file_tool = WriteFileTool(_provider)
create_file_tool = CreateFileTool(_provider)
list_directory_tool = ListDirectoryTool(_provider)
search_files_tool = SearchFilesTool(_provider)
search_text_tool = SearchTextTool(_provider)
