import subprocess

import pytest

from app.memory.confirmation_store import ConfirmationStore
from app.memory.conversation_store import ConversationStore
from app.tools.filesystem.filesystem_tools import ReadFileTool, WriteFileTool
from app.tools.filesystem.providers.local_provider import LocalFilesystemProvider
from app.tools.git.git_tools import CommitTool, DiffTool, StageTool
from app.tools.git.providers.local_provider import LocalGitProvider
from app.tools.workspace import Workspace
from app.workflows.engine import WorkflowEngine
from app.workflows.library.file_update_and_commit import file_update_and_commit_workflow
from app.workflows.runs import WorkflowRunStore
from tests.fakes import FakeRegistry, FakeWorkflowRegistry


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
    (repo_path / "notes.md").write_text("old content\n")
    subprocess.run(["git", "-C", str(repo_path), "add", "notes.md"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo_path), "commit", "-m", "Initial commit"], check=True, capture_output=True
    )
    return repo_path


@pytest.fixture
def tool_registry(tmp_path):
    fs_provider = LocalFilesystemProvider(Workspace([str(tmp_path)]))
    git_provider = LocalGitProvider(Workspace([str(tmp_path)]))
    return FakeRegistry(
        {
            "read_file": ReadFileTool(fs_provider),
            "write_file": WriteFileTool(fs_provider),
            "git_diff": DiffTool(git_provider),
            "git_stage": StageTool(git_provider),
            "git_commit": CommitTool(git_provider),
        }
    )


def make_engine(db_session, tool_registry):
    return WorkflowEngine(
        tool_registry=tool_registry,
        workflow_registry=FakeWorkflowRegistry({file_update_and_commit_workflow.name: file_update_and_commit_workflow}),
        workflow_run_store=WorkflowRunStore(db_session),
        confirmation_store=ConfirmationStore(db_session),
        conversation_store=ConversationStore(db_session),
    )


def test_full_run_reads_writes_diffs_stages_and_commits(db_session, repo, tool_registry):
    engine = make_engine(db_session, tool_registry)
    initial_input = {
        "path": str(repo / "notes.md"),
        "new_content": "new content\n",
        "repo_path": str(repo),
        "commit_message": "Update notes",
    }

    result = engine.start(file_update_and_commit_workflow, initial_input)
    assert result.type == "paused_for_approval"
    assert result.step_id == "write"

    result = engine.resolve_confirmation(result.confirmation_id, approved=True)
    # diff is read-only and runs silently in between -- next pause is "stage".
    assert result.type == "paused_for_approval"
    assert result.step_id == "stage"

    result = engine.resolve_confirmation(result.confirmation_id, approved=True)
    assert result.type == "paused_for_approval"
    assert result.step_id == "commit"

    result = engine.resolve_confirmation(result.confirmation_id, approved=True)
    assert result.type == "completed"

    assert (repo / "notes.md").read_text() == "new content\n"
    log = subprocess.run(
        ["git", "-C", str(repo), "log", "--oneline"], capture_output=True, text=True, check=True
    )
    assert "Update notes" in log.stdout


def test_rejecting_the_write_step_stops_before_any_git_operation(db_session, repo, tool_registry):
    engine = make_engine(db_session, tool_registry)
    initial_input = {"path": str(repo / "notes.md"), "new_content": "new content\n", "repo_path": str(repo)}

    result = engine.start(file_update_and_commit_workflow, initial_input)
    result = engine.resolve_confirmation(result.confirmation_id, approved=False)

    assert result.type == "failed"
    assert (repo / "notes.md").read_text() == "old content\n"
    log = subprocess.run(
        ["git", "-C", str(repo), "log", "--oneline"], capture_output=True, text=True, check=True
    )
    assert log.stdout.count("\n") == 1  # only the fixture's initial commit


def test_commit_message_defaults_to_the_filename_when_not_supplied(db_session, repo, tool_registry):
    engine = make_engine(db_session, tool_registry)
    initial_input = {"path": str(repo / "notes.md"), "new_content": "new content\n", "repo_path": str(repo)}

    result = engine.start(file_update_and_commit_workflow, initial_input)
    result = engine.resolve_confirmation(result.confirmation_id, approved=True)  # write -> pauses at stage
    assert "notes.md" in result.summary

    result = engine.resolve_confirmation(result.confirmation_id, approved=True)  # stage -> pauses at commit
    assert "Update notes.md" in result.summary

    result = engine.resolve_confirmation(result.confirmation_id, approved=True)  # commit
    assert result.type == "completed"
