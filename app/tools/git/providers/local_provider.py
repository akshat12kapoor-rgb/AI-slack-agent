import subprocess
from datetime import datetime
from pathlib import Path

from app.tools.git.providers.base import GitProvider
from app.tools.git.schemas import BranchResult, GitCommitInfo, GitStatusEntry, GitStatusResult
from app.tools.workspace import Workspace

_STATUS_CODES = {
    "M": "modified",
    "A": "added",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
    "U": "unmerged",
    "?": "untracked",
}
# Non-printable separators so a commit message/author containing "|" or "," (a
# far more likely occurrence) can never be mistaken for the format's own
# delimiters when parsing `git log`'s output back apart.
_FIELD_SEP = "\x1f"
_RECORD_SEP = "\x1e"


class LocalGitProvider(GitProvider):
    """Shells out to the real `git` binary via subprocess.run() with argument
    LISTS only -- never shell=True, never a string-built command -- since
    repo paths, file paths, and commit messages can all originate from
    LLM-controlled tool arguments. Every repo_path/file path is validated
    through the injected Workspace before any subprocess call touches it.
    """

    def __init__(self, workspace: Workspace):
        self._workspace = workspace

    def _resolve_repo(self, repo_path: str) -> Path:
        return self._workspace.resolve(repo_path)

    def _run(self, repo_path: str, *args: str, allow_failure: bool = False) -> str:
        resolved = self._resolve_repo(repo_path)
        result = subprocess.run(
            ["git", "-C", str(resolved), *args], capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            if allow_failure:
                return ""
            raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result.stdout

    def init(self, repo_path: str, initial_branch: str) -> bool:
        resolved = self._resolve_repo(repo_path)
        if (resolved / ".git").is_dir():
            return True

        # Unlike every other method here, this can't use _run(): `git -C <dir>`
        # requires the directory to already exist, and the whole point of init is
        # that it may not. `git init <path>` creates it, including parents.
        resolved.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            ["git", "init", "-b", initial_branch, str(resolved)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"git init failed: {result.stderr.strip()}")
        return False

    def _current_branch(self, repo_path: str) -> str:
        # `rev-parse --abbrev-ref HEAD` fails outright on a repository with no
        # commits yet ("ambiguous argument 'HEAD'"), which is exactly the state
        # every freshly git_init-ed project is in. `branch --show-current` reads
        # the HEAD ref directly and works before the first commit.
        return self._run(repo_path, "branch", "--show-current").strip()

    def status(self, repo_path: str) -> GitStatusResult:
        branch = self._current_branch(repo_path)
        porcelain = self._run(repo_path, "status", "--porcelain")
        entries = []
        for line in porcelain.splitlines():
            if not line:
                continue
            code, path = line[:2].strip(), line[3:]
            entries.append(GitStatusEntry(path=path, status=_STATUS_CODES.get(code[:1], code)))
        return GitStatusResult(branch=branch, entries=entries)

    def diff(self, repo_path: str, staged: bool) -> str:
        args = ("diff", "--staged") if staged else ("diff",)
        return self._run(repo_path, *args)

    def log(self, repo_path: str, max_count: int) -> list[GitCommitInfo]:
        # An unborn HEAD (no commits yet) makes `git log` exit non-zero. That's
        # an empty history, not an error -- a freshly initialised repo is a
        # perfectly valid thing to ask for the log of.
        if not self._run(repo_path, "rev-parse", "--verify", "--quiet", "HEAD", allow_failure=True).strip():
            return []
        output = self._run(
            repo_path,
            "log",
            f"-{max_count}",
            "--date=iso-strict",
            f"--pretty=format:%H{_FIELD_SEP}%an{_FIELD_SEP}%ad{_FIELD_SEP}%s{_RECORD_SEP}",
        )
        commits = []
        for record in output.split(_RECORD_SEP):
            record = record.strip()
            if not record:
                continue
            sha, author, date, message = record.split(_FIELD_SEP)
            commits.append(
                GitCommitInfo(sha=sha, author=author, date=datetime.fromisoformat(date), message=message)
            )
        return commits

    def branch(self, repo_path: str) -> BranchResult:
        current = self._current_branch(repo_path)
        raw = self._run(repo_path, "branch", "--format=%(refname:short)")
        branches = [line.strip() for line in raw.splitlines() if line.strip()]
        return BranchResult(current=current, branches=branches)

    def stage(self, repo_path: str, paths: list[str]) -> list[str]:
        # git stages paths relative to the repository root, so each one is
        # joined against the repo and re-validated -- Workspace.resolve_relative()
        # owns that join so the next capability taking sub-root-relative
        # arguments doesn't have to reinvent it.
        resolved_repo = self._resolve_repo(repo_path)
        resolved_paths = [str(self._workspace.resolve_relative(resolved_repo, p)) for p in paths]
        self._run(repo_path, "add", "--", *resolved_paths)
        return paths

    def commit(self, repo_path: str, message: str) -> str:
        self._run(repo_path, "commit", "-m", message)
        return self._run(repo_path, "rev-parse", "HEAD").strip()
