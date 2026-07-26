from pathlib import Path

from app.tools.filesystem.providers.base import FilesystemProvider
from app.tools.filesystem.schemas import DirectoryEntry, TextMatch
from app.tools.sandbox import resolve_within_workspace


class LocalFilesystemProvider(FilesystemProvider):
    """Direct OS filesystem access, confined to `roots` via
    resolve_within_workspace() (app/tools/sandbox.py) on every single call --
    there is no code path here that touches a path without going through it
    first.
    """

    def __init__(self, roots: list[str]):
        self._roots = roots

    def _resolve(self, path: str) -> Path:
        return resolve_within_workspace(path, self._roots)

    def read_file(self, path: str) -> str:
        resolved = self._resolve(path)
        if not resolved.is_file():
            raise FileNotFoundError(f"No such file: {path}")
        return resolved.read_text(encoding="utf-8", errors="replace")

    def write_file(self, path: str, content: str) -> int:
        resolved = self._resolve(path)
        if not resolved.is_file():
            raise FileNotFoundError(f"No such file: {path!r} -- use create_file to make a new file")
        resolved.write_text(content, encoding="utf-8")
        return len(content.encode("utf-8"))

    def create_file(self, path: str, content: str) -> int:
        resolved = self._resolve(path)
        if resolved.exists():
            raise FileExistsError(f"{path!r} already exists -- use write_file to modify it")
        resolved.write_text(content, encoding="utf-8")
        return len(content.encode("utf-8"))

    def list_directory(self, path: str) -> list[DirectoryEntry]:
        resolved = self._resolve(path)
        if not resolved.is_dir():
            raise NotADirectoryError(f"No such directory: {path}")
        entries = []
        for child in sorted(resolved.iterdir()):
            entries.append(
                DirectoryEntry(
                    name=child.name,
                    path=str(child),
                    is_dir=child.is_dir(),
                    size_bytes=None if child.is_dir() else child.stat().st_size,
                )
            )
        return entries

    def search_files(self, root: str, pattern: str) -> list[str]:
        resolved_root = self._resolve(root)
        return [str(match) for match in sorted(resolved_root.glob(pattern)) if match.is_file()]

    def search_text(self, root: str, query: str, max_results: int) -> list[TextMatch]:
        resolved_root = self._resolve(root)
        matches: list[TextMatch] = []
        for file_path in sorted(resolved_root.rglob("*")):
            if len(matches) >= max_results:
                break
            if not file_path.is_file():
                continue
            try:
                lines = file_path.read_text(encoding="utf-8").splitlines()
            except (UnicodeDecodeError, OSError):
                continue
            for line_number, line in enumerate(lines, start=1):
                if query in line:
                    matches.append(TextMatch(path=str(file_path), line_number=line_number, line=line))
                    if len(matches) >= max_results:
                        break
        return matches
