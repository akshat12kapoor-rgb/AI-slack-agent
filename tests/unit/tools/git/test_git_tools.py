import subprocess

import pytest

from app.tools.git.git_tools import (
    BranchTool,
    CommitTool,
    DiffTool,
    InitTool,
    LogTool,
    StageTool,
    StatusTool,
)
from app.tools.git.providers.local_provider import LocalGitProvider
from app.tools.git.schemas import CommitArgs, DiffArgs, InitArgs, LogArgs, RepoPathArgs, StageArgs
from app.tools.workspace import Workspace


@pytest.fixture
def repo(tmp_path):
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo_path)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo_path), "config", "user.email", "test@example.com"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(repo_path), "config", "user.name", "Test User"], check=True, capture_output=True
    )
    (repo_path / "README.md").write_text("hello\n")
    subprocess.run(["git", "-C", str(repo_path), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo_path), "commit", "-m", "Initial commit"], check=True, capture_output=True
    )
    return repo_path


@pytest.fixture
def provider(tmp_path):
    return LocalGitProvider(Workspace([str(tmp_path)]))


def test_init_tool_is_approval_gated_and_delegates(tmp_path, provider):
    tool = InitTool(provider)

    result = tool.execute(InitArgs(repo_path=str(tmp_path / "NewProj")))

    assert tool.requires_approval is True
    assert result.already_existed is False
    assert (tmp_path / "NewProj" / ".git").is_dir()


def test_status_tool_is_not_approval_gated(repo, provider):
    tool = StatusTool(provider)

    result = tool.execute(RepoPathArgs(repo_path=str(repo)))

    assert tool.requires_approval is False
    assert result.branch == "main"


def test_diff_tool_is_not_approval_gated(repo, provider):
    (repo / "README.md").write_text("hello\nmore\n")
    tool = DiffTool(provider)

    result = tool.execute(DiffArgs(repo_path=str(repo)))

    assert tool.requires_approval is False
    assert "more" in result.diff


def test_log_tool_is_not_approval_gated(repo, provider):
    tool = LogTool(provider)

    result = tool.execute(LogArgs(repo_path=str(repo)))

    assert tool.requires_approval is False
    assert result.commits[0].message == "Initial commit"


def test_branch_tool_is_not_approval_gated(repo, provider):
    tool = BranchTool(provider)

    result = tool.execute(RepoPathArgs(repo_path=str(repo)))

    assert tool.requires_approval is False
    assert result.current == "main"


def test_stage_tool_is_approval_gated_and_delegates(repo, provider):
    (repo / "new.txt").write_text("new")
    tool = StageTool(provider)

    result = tool.execute(StageArgs(repo_path=str(repo), paths=["new.txt"]))

    assert tool.requires_approval is True
    assert result.staged == ["new.txt"]


def test_commit_tool_is_approval_gated_and_delegates(repo, provider):
    (repo / "new.txt").write_text("new")
    provider.stage(str(repo), ["new.txt"])
    tool = CommitTool(provider)

    result = tool.execute(CommitArgs(repo_path=str(repo), message="Add new file"))

    assert tool.requires_approval is True
    assert result.message == "Add new file"
    assert len(result.sha) == 40


@pytest.mark.parametrize(
    "tool_cls", [InitTool, StatusTool, DiffTool, LogTool, BranchTool, StageTool, CommitTool]
)
def test_every_git_tool_has_routing_metadata(provider, tool_cls):
    tool = tool_cls(provider)
    assert tool.category == "git"
    assert tool.keywords
    assert tool.verbs
