from pathlib import Path


def resolve_within_workspace(path: str, roots: list[str]) -> Path:
    """Resolves `path` to an absolute, symlink-resolved location and verifies it
    falls under at least one configured workspace root. Shared by the Filesystem
    and Git capabilities -- one place to get sandbox enforcement right instead
    of two.

    Resolving symlinks (Path.resolve() does this) is what actually matters here:
    checking the raw path string would let a symlink placed inside the
    workspace point outside it and slip through untouched.
    """
    if not roots:
        raise PermissionError(
            "No workspace roots are configured (Settings.workspace_roots) -- "
            "filesystem/git access is disabled until at least one is set."
        )

    resolved = Path(path).resolve()

    for root in roots:
        if resolved.is_relative_to(Path(root).resolve()):
            return resolved

    raise PermissionError(f"Path {path!r} (resolved: {resolved}) is outside all configured workspace roots")
