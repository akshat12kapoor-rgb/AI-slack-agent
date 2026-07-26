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

    def __init__(self, roots: list[str]):
        self._roots = [Path(root).resolve() for root in roots]

    @property
    def roots(self) -> list[Path]:
        return list(self._roots)

    def resolve(self, path: str) -> Path:
        """Resolves `path` to an absolute, symlink-resolved location and verifies
        it falls under one of this workspace's roots.

        Resolving symlinks (Path.resolve() does this) is what actually matters:
        checking the raw path string would let a symlink placed inside the
        workspace point outside it and slip through untouched.
        """
        if not self._roots:
            raise PermissionError(
                "No workspace roots are configured (Settings.workspace_roots) -- "
                "filesystem/git access is disabled until at least one is set."
            )

        resolved = Path(path).resolve()
        for root in self._roots:
            if resolved.is_relative_to(root):
                return resolved

        raise PermissionError(
            f"Path {path!r} (resolved: {resolved}) is outside all configured workspace roots"
        )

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


@lru_cache
def get_workspace() -> Workspace:
    """The one place workspace configuration is read, so capabilities can't
    drift apart on it. Fails closed: Settings.workspace_roots defaults to empty,
    and an empty Workspace rejects every path."""
    return Workspace(get_settings().workspace_roots)
