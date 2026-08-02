import subprocess

import pytest

from app.tools.git.providers.local_provider import LocalGitProvider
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


def test_init_creates_a_new_repository(tmp_path, provider):
    new_repo = tmp_path / "BrandNewProject"

    already_existed = provider.init(str(new_repo), "main")

    assert already_existed is False
    assert (new_repo / ".git").is_dir()
    assert provider.branch(str(new_repo)).current == "main"


def test_init_creates_missing_parent_directories(tmp_path, provider):
    nested = tmp_path / "a" / "b" / "NewRepo"

    provider.init(str(nested), "main")

    assert (nested / ".git").is_dir()


def test_init_on_an_existing_repository_is_a_no_op(repo, provider):
    before = provider.log(str(repo), max_count=10)

    already_existed = provider.init(str(repo), "main")

    assert already_existed is True
    assert provider.log(str(repo), max_count=10)[0].sha == before[0].sha


def test_init_respects_a_custom_initial_branch(tmp_path, provider):
    new_repo = tmp_path / "CustomBranch"

    provider.init(str(new_repo), "develop")

    assert provider.branch(str(new_repo)).current == "develop"


def test_init_outside_the_workspace_is_rejected(tmp_path):
    from app.tools.workspace import Workspace

    provider = LocalGitProvider(Workspace([str(tmp_path / "root")]))
    escaped = tmp_path / "escaped-repo"

    with pytest.raises(PermissionError):
        provider.init(str(escaped), "main")
    assert not escaped.exists()


def test_init_then_stage_and_commit_round_trips(tmp_path, provider):
    import subprocess as sp

    new_repo = tmp_path / "FullFlow"
    provider.init(str(new_repo), "main")
    sp.run(["git", "-C", str(new_repo), "config", "user.email", "t@e.com"], check=True, capture_output=True)
    sp.run(["git", "-C", str(new_repo), "config", "user.name", "T"], check=True, capture_output=True)
    (new_repo / "README.md").write_text("# hi")

    provider.stage(str(new_repo), ["README.md"])
    provider.commit(str(new_repo), "Initial commit")

    assert provider.log(str(new_repo), max_count=1)[0].message == "Initial commit"


def test_status_reports_an_untracked_file(repo, provider):
    (repo / "new.txt").write_text("new")

    result = provider.status(str(repo))

    assert result.branch == "main"
    assert any(e.path == "new.txt" and e.status == "untracked" for e in result.entries)


def test_diff_shows_unstaged_changes(repo, provider):
    (repo / "README.md").write_text("hello\nmore\n")

    diff = provider.diff(str(repo), staged=False)

    assert "more" in diff


def test_diff_staged_shows_only_staged_changes(repo, provider):
    (repo / "README.md").write_text("hello\nmore\n")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True, capture_output=True)

    staged_diff = provider.diff(str(repo), staged=True)
    unstaged_diff = provider.diff(str(repo), staged=False)

    assert "more" in staged_diff
    assert unstaged_diff == ""


def test_log_returns_commits_most_recent_first(repo, provider):
    commits = provider.log(str(repo), max_count=10)

    assert len(commits) == 1
    assert commits[0].message == "Initial commit"
    assert commits[0].author == "Test User"


def test_branch_returns_current_and_all_branches(repo, provider):
    result = provider.branch(str(repo))

    assert result.current == "main"
    assert "main" in result.branches


def test_stage_then_commit_creates_a_real_commit(repo, provider):
    (repo / "new.txt").write_text("new file")

    staged = provider.stage(str(repo), ["new.txt"])
    assert staged == ["new.txt"]

    sha = provider.commit(str(repo), "Add new file")

    commits = provider.log(str(repo), max_count=10)
    assert len(commits) == 2
    assert commits[0].sha == sha
    assert commits[0].message == "Add new file"


def test_commit_with_nothing_staged_raises(repo, provider):
    with pytest.raises(RuntimeError):
        provider.commit(str(repo), "Nothing to commit")


def test_repo_path_outside_workspace_root_is_rejected(tmp_path, repo):
    provider = LocalGitProvider(Workspace([str(tmp_path / "somewhere-else")]))

    with pytest.raises(PermissionError):
        provider.status(str(repo))


def test_stage_path_escaping_the_workspace_is_rejected(tmp_path, repo, provider):
    # repo is tmp_path/repo and the workspace root is tmp_path itself, so the
    # traversal has to climb two levels (out of repo/, then out of tmp_path/)
    # to actually land outside the sandboxed root.
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret")

    with pytest.raises(PermissionError):
        provider.stage(str(repo), [f"../../{outside.name}"])


def test_status_works_on_a_freshly_initialised_repo(tmp_path, provider):
    # The state every git_init-ed project starts in: no commits yet.
    new_repo = tmp_path / "Fresh"
    provider.init(str(new_repo), "main")
    (new_repo / "README.md").write_text("# hi")

    result = provider.status(str(new_repo))

    assert result.branch == "main"
    assert any(e.path == "README.md" and e.status == "untracked" for e in result.entries)


def test_branch_works_on_a_freshly_initialised_repo(tmp_path, provider):
    new_repo = tmp_path / "Fresh2"
    provider.init(str(new_repo), "main")

    assert provider.branch(str(new_repo)).current == "main"


def test_log_on_a_repo_with_no_commits_is_empty_not_an_error(tmp_path, provider):
    new_repo = tmp_path / "Fresh3"
    provider.init(str(new_repo), "main")

    assert provider.log(str(new_repo), max_count=10) == []
