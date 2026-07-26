import pytest

from app.tools.filesystem.filesystem_tools import (
    CreateFileTool,
    ListDirectoryTool,
    ReadFileTool,
    SearchFilesTool,
    SearchTextTool,
    WriteFileTool,
)
from app.tools.filesystem.providers.local_provider import LocalFilesystemProvider
from app.tools.filesystem.schemas import (
    CreateFileArgs,
    ListDirectoryArgs,
    ReadFileArgs,
    SearchFilesArgs,
    SearchTextArgs,
    WriteFileArgs,
)
from app.tools.workspace import Workspace


@pytest.fixture
def provider(tmp_path):
    return LocalFilesystemProvider(Workspace([str(tmp_path)]))


def test_read_file_tool_is_not_approval_gated_and_delegates(tmp_path, provider):
    (tmp_path / "a.txt").write_text("content")
    tool = ReadFileTool(provider)

    result = tool.execute(ReadFileArgs(path=str(tmp_path / "a.txt")))

    assert tool.requires_approval is False
    assert result.content == "content"


def test_write_file_tool_is_approval_gated_and_delegates(tmp_path, provider):
    target = tmp_path / "a.txt"
    target.write_text("old")
    tool = WriteFileTool(provider)

    result = tool.execute(WriteFileArgs(path=str(target), content="new"))

    assert tool.requires_approval is True
    assert target.read_text() == "new"
    assert result.bytes_written == len("new")


def test_create_file_tool_is_approval_gated_and_delegates(tmp_path, provider):
    target = tmp_path / "new.txt"
    tool = CreateFileTool(provider)

    tool.execute(CreateFileArgs(path=str(target), content="hi"))

    assert tool.requires_approval is True
    assert target.read_text() == "hi"


def test_list_directory_tool_is_not_approval_gated(tmp_path, provider):
    (tmp_path / "a.txt").write_text("")
    tool = ListDirectoryTool(provider)

    result = tool.execute(ListDirectoryArgs(path=str(tmp_path)))

    assert tool.requires_approval is False
    assert any(e.name == "a.txt" for e in result.entries)


def test_search_files_tool_is_not_approval_gated(tmp_path, provider):
    (tmp_path / "a.py").write_text("")
    tool = SearchFilesTool(provider)

    result = tool.execute(SearchFilesArgs(root=str(tmp_path), pattern="*.py"))

    assert tool.requires_approval is False
    assert result.paths == [str(tmp_path / "a.py")]


def test_search_text_tool_is_not_approval_gated(tmp_path, provider):
    (tmp_path / "a.txt").write_text("needle in a haystack")
    tool = SearchTextTool(provider)

    result = tool.execute(SearchTextArgs(root=str(tmp_path), query="needle", max_results=10))

    assert tool.requires_approval is False
    assert len(result.matches) == 1


@pytest.mark.parametrize(
    "tool_cls",
    [ReadFileTool, WriteFileTool, CreateFileTool, ListDirectoryTool, SearchFilesTool, SearchTextTool],
)
def test_every_filesystem_tool_has_routing_metadata(provider, tool_cls):
    tool = tool_cls(provider)
    assert tool.category == "filesystem"
    assert tool.keywords
    assert tool.verbs
