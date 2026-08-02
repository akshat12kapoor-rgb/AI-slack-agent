from abc import ABC, abstractmethod

from app.tools.git.schemas import BranchResult, GitCommitInfo, GitStatusResult


class GitProvider(ABC):
    """Backing implementation for git operations, mirroring
    CalendarProvider/GmailProvider/FilesystemProvider's pattern. The only
    implementation (LocalGitProvider) shells out to the real `git` binary --
    there's no external API to fake here either.
    """

    @abstractmethod
    def init(self, repo_path: str, initial_branch: str) -> bool:
        """Creates a repository (and its directory) if absent. Returns True if a
        repository was already there, in which case this is a no-op."""
        raise NotImplementedError

    @abstractmethod
    def status(self, repo_path: str) -> GitStatusResult:
        raise NotImplementedError

    @abstractmethod
    def diff(self, repo_path: str, staged: bool) -> str:
        raise NotImplementedError

    @abstractmethod
    def log(self, repo_path: str, max_count: int) -> list[GitCommitInfo]:
        raise NotImplementedError

    @abstractmethod
    def branch(self, repo_path: str) -> BranchResult:
        raise NotImplementedError

    @abstractmethod
    def stage(self, repo_path: str, paths: list[str]) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def commit(self, repo_path: str, message: str) -> str:
        """Returns the new commit's sha."""
        raise NotImplementedError
