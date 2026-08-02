from pydantic import BaseModel

from app.tools.git.base import GitTool
from app.tools.git.providers.base import GitProvider
from app.tools.git.providers.local_provider import LocalGitProvider
from app.tools.git.schemas import (
    CommitArgs,
    CommitResult,
    DiffArgs,
    DiffResult,
    InitArgs,
    InitResult,
    LogArgs,
    LogResult,
    RepoPathArgs,
    StageArgs,
    StageResult,
)
from app.tools.workspace import get_workspace


def _build_provider() -> GitProvider:
    return LocalGitProvider(get_workspace())


class InitTool(GitTool):
    name = "git_init"
    description = (
        "Create a new git repository, making the directory if it doesn't exist. "
        "Use this before git_stage/git_commit on a project that isn't a repo yet. "
        "Does nothing if a repository is already there. Requires user confirmation "
        "before it takes effect."
    )
    input_schema = InitArgs
    requires_approval = True
    verbs = frozenset({"init", "initialize", "create"})

    def __init__(self, provider: GitProvider):
        self._provider = provider

    def execute(self, args: InitArgs) -> BaseModel:
        already_existed = self._provider.init(args.repo_path, args.initial_branch)
        return InitResult(
            repo_path=args.repo_path,
            initial_branch=args.initial_branch,
            already_existed=already_existed,
        )


class StatusTool(GitTool):
    name = "git_status"
    description = "Show the current branch and working-tree status (modified/added/deleted/untracked files) of a git repository."
    input_schema = RepoPathArgs
    requires_approval = False
    verbs = frozenset({"check", "show"})

    def __init__(self, provider: GitProvider):
        self._provider = provider

    def execute(self, args: RepoPathArgs) -> BaseModel:
        return self._provider.status(args.repo_path)


class DiffTool(GitTool):
    name = "git_diff"
    description = "Show the diff of unstaged (or, if staged=True, staged) changes in a git repository."
    input_schema = DiffArgs
    requires_approval = False
    verbs = frozenset({"show", "compare"})
    entities = frozenset({"diff", "changes"})

    def __init__(self, provider: GitProvider):
        self._provider = provider

    def execute(self, args: DiffArgs) -> BaseModel:
        return DiffResult(diff=self._provider.diff(args.repo_path, args.staged))


class LogTool(GitTool):
    name = "git_log"
    description = "Show recent commit history of a git repository, most recent first."
    input_schema = LogArgs
    requires_approval = False
    verbs = frozenset({"show", "list"})
    entities = frozenset({"history", "log"})

    def __init__(self, provider: GitProvider):
        self._provider = provider

    def execute(self, args: LogArgs) -> BaseModel:
        return LogResult(commits=self._provider.log(args.repo_path, args.max_count))


class BranchTool(GitTool):
    name = "git_branch"
    description = "Show the current branch and list all local branches of a git repository."
    input_schema = RepoPathArgs
    requires_approval = False
    verbs = frozenset({"show", "list"})
    entities = frozenset({"branch"})

    def __init__(self, provider: GitProvider):
        self._provider = provider

    def execute(self, args: RepoPathArgs) -> BaseModel:
        return self._provider.branch(args.repo_path)


class StageTool(GitTool):
    name = "git_stage"
    description = (
        "Stage file changes for the next commit (git add). Requires user "
        "confirmation before it takes effect."
    )
    input_schema = StageArgs
    requires_approval = True
    verbs = frozenset({"stage", "add"})

    def __init__(self, provider: GitProvider):
        self._provider = provider

    def execute(self, args: StageArgs) -> BaseModel:
        return StageResult(staged=self._provider.stage(args.repo_path, args.paths))


class CommitTool(GitTool):
    name = "git_commit"
    description = "Commit staged changes to a git repository. Requires user confirmation before it takes effect."
    input_schema = CommitArgs
    requires_approval = True
    verbs = frozenset({"commit", "save"})

    def __init__(self, provider: GitProvider):
        self._provider = provider

    def execute(self, args: CommitArgs) -> BaseModel:
        sha = self._provider.commit(args.repo_path, args.message)
        return CommitResult(sha=sha, message=args.message)


_provider = _build_provider()

git_init_tool = InitTool(_provider)
git_status_tool = StatusTool(_provider)
git_diff_tool = DiffTool(_provider)
git_log_tool = LogTool(_provider)
git_branch_tool = BranchTool(_provider)
git_stage_tool = StageTool(_provider)
git_commit_tool = CommitTool(_provider)
