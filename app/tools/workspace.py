from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

from app.config.settings import get_settings


class Workspace:
    """The validated project roots JARVIS may touch, and the path resolution
    every capability needs to stay inside them.

    Deliberately a value object, NOT an execution context: it resolves and
    validates paths, and does nothing else. Capabilities that later need a cwd,
    an environment, or a long-lived process (Terminal, LSP, build systems)
    should own that themselves rather than growing it here.

    Filesystem and Git consume this instead of each carrying their own copy of
    `roots` and their own sandbox checks -- which is what they did before, and
    which had already started to drift (Git grew its own repo-relative join,
    duplicated nowhere else and easy to get subtly wrong in the next capability
    that needs it -- now `resolve_relative()` below).
    """

    def __init__(self, roots: list[str], excludes: list[str] | None = None):
        self._roots = [Path(root).resolve() for root in roots]
        self._excludes = list(excludes or [])

    @property
    def roots(self) -> list[Path]:
        return list(self._roots)

    @property
    def excludes(self) -> list[str]:
        return list(self._excludes)

    def _to_absolute(self, path: str) -> Path:
        """Interprets a relative path against the workspace roots rather than the
        process's working directory.

        Relative paths resolved against os.getcwd() always landed on /srv/app --
        never a root -- so every relative path the model produced ('.',
        'Desktop', 'JARVIS/app') failed with a confusing permission error. Roots
        are the only meaningful base here, so `JARVIS/app/main.py` now just
        works, and `.` means the root rather than a rejection.

        This cannot widen the sandbox: the result is still validated against the
        roots below, so '../../etc/passwd' is rejected exactly as before.
        """
        candidate = Path(path).expanduser()
        if candidate.is_absolute():
            return candidate.resolve()

        resolved_candidates = [(root / candidate).resolve() for root in self._roots]
        for resolved in resolved_candidates:
            if resolved.exists():
                return resolved
        return resolved_candidates[0]

    def _excluded_component(self, resolved: Path) -> str | None:
        """Returns the first path component matching an exclude pattern, if any.

        Matching per *component* rather than against the whole path means one
        pattern covers a name wherever it appears -- `secrets` denies
        `<any-project>/secrets/token.json` without needing a rule per project.

        Case is ignored on both sides because macOS filesystems ignore it:
        '.ENV' opens '.env', so a case-sensitive match here is a bypass.
        """
        for part in resolved.parts:
            for pattern in self._excludes:
                if fnmatchcase(part.casefold(), pattern.casefold()):
                    return part
        return None

    def resolve(self, path: str) -> Path:
        """Resolves `path` to an absolute, symlink-resolved location, verifies it
        falls under one of this workspace's roots, and verifies no component is
        excluded.

        Resolving symlinks (Path.resolve() does this) is what actually matters:
        checking the raw path string would let a symlink placed inside the
        workspace point outside it -- or point *at* an excluded file from an
        innocuous-looking name -- and slip through untouched.

        Excludes are checked against the resolved path and deny even inside an
        allowed root: deny beats allow. Roots are coarse (a whole projects
        directory); excludes are what keep credentials unreachable when a root
        legitimately contains something sensitive.
        """
        if not self._roots:
            raise PermissionError(
                "No workspace roots are configured (Settings.workspace_roots) -- "
                "filesystem/git access is disabled until at least one is set."
            )

        resolved = self._to_absolute(path)
        if not any(resolved.is_relative_to(root) for root in self._roots):
            raise PermissionError(
                f"Path {path!r} (resolved: {resolved}) is outside all configured workspace roots"
            )

        excluded = self._excluded_component(resolved)
        if excluded is not None:
            raise PermissionError(
                f"Path {path!r} (resolved: {resolved}) is blocked: {excluded!r} matches a "
                "configured workspace exclusion (Settings.workspace_excludes)"
            )

        return resolved

    def allows(self, path: Path) -> bool:
        """Whether resolve() would accept `path`.

        For capabilities that walk a tree: validating the starting directory says
        nothing about the files beneath it, so each one has to be checked too.
        """
        try:
            self.resolve(str(path))
        except PermissionError:
            return False
        return True

    def resolve_relative(self, base: Path, path: str) -> Path:
        """Resolves `path` interpreted relative to `base`, then validates the
        result exactly as resolve() does -- for capabilities whose arguments are
        relative to some sub-root rather than absolute (git stages file paths
        relative to the repository root).

        Validating the *joined* result rather than `base` is what makes this
        safe regardless of what `base` is: a traversal in `path` that climbs out
        of the workspace is rejected the same as any other escape.
        """
        return self.resolve(str(base / path))


    def projects(self, limit: int = 30) -> list[str]:
        """Top-level directory names under each root -- the "projects" a user
        would name in conversation. Cheap (one iterdir per root) and small, which
        is what makes it worth putting straight into the prompt instead of making
        the model spend a list_directory call discovering it."""
        names: list[str] = []
        for root in self._roots:
            if not root.is_dir():
                continue
            for child in sorted(root.iterdir()):
                if not child.is_dir() or child.name.startswith("."):
                    continue
                if self._excluded_component(child) is not None:
                    continue
                names.append(child.name)
                if len(names) >= limit:
                    return names
        return names


def describe_workspace_for_tools() -> str:
    """One short sentence appended to every filesystem/git tool schema.

    Kept to a sentence deliberately: it is repeated across every selected tool
    schema on every request, so it trades directly against the token budget the
    ToolRouter and history window exist to protect.
    """
    workspace = get_workspace()
    if not workspace.roots:
        return "No workspace root is configured, so this tool will reject every path."
    root = workspace.roots[0]
    return (
        f"Paths are relative to the workspace root {root} (e.g. 'my-project/src/main.py'), "
        f"or absolute beneath it. Never pass '~' or paths outside the root."
    )


@lru_cache
def get_workspace() -> Workspace:
    """The one place workspace configuration is read, so capabilities can't
    drift apart on it. Fails closed: Settings.workspace_roots defaults to empty,
    and an empty Workspace rejects every path."""
    settings = get_settings()
    return Workspace(settings.workspace_roots, settings.workspace_excludes)
