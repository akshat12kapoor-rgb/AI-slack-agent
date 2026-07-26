import subprocess
from datetime import datetime
from pathlib import Path

from app.tools.git.providers.base import GitProvider
from app.tools.git.schemas import BranchResult, GitCommitInfo, GitStatusEntry, GitStatusResult
from app.tools.sandbox import resolve_within_workspace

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
    through resolve_within_workspace() (app/tools/sandbox.py) before any
    subprocess call touches it.
    """

    def __init__(self, roots: list[str]):
        self._roots = roots

    def _resolve_repo(self, repo_path: str) -> Path:
        return resolve_within_workspace(repo_path, self._roots)

    def _run(self, repo_path: str, *args: str) -> str:
        resolved = self._resolve_repo(repo_path)
        result = subprocess.run(
            ["git", "-C", str(resolved), *args], capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result.stdout

    def status(self, repo_path: str) -> GitStatusResult:
        branch = self._run(repo_path, "rev-parse", "--abbrev-ref", "HEAD").strip()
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
        current = self._run(repo_path, "rev-parse", "--abbrev-ref", "HEAD").strip()
        raw = self._run(repo_path, "branch", "--format=%(refname:short)")
        branches = [line.strip() for line in raw.splitlines() if line.strip()]
        return BranchResult(current=current, branches=branches)

    def stage(self, repo_path: str, paths: list[str]) -> list[str]:
        resolved_repo = self._resolve_repo(repo_path)
        resolved_paths = [str(resolve_within_workspace(str(resolved_repo / p), self._roots)) for p in paths]
        self._run(repo_path, "add", "--", *resolved_paths)
        return paths

    def commit(self, repo_path: str, message: str) -> str:
        self._run(repo_path, "commit", "-m", message)
        return self._run(repo_path, "rev-parse", "HEAD").strip()
