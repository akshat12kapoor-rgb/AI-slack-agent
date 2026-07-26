from abc import ABC, abstractmethod

from app.tools.filesystem.schemas import DirectoryEntry, TextMatch


class FilesystemProvider(ABC):
    """Backing implementation for filesystem access, mirroring
    CalendarProvider/GmailProvider's pattern: every Filesystem Tool resolves one
    of these rather than touching disk directly. Unlike Calendar/Gmail there's
    no external API to fake, so there's no Mock/Real split -- tests just point
    the one real implementation at a temporary directory.
    """

    @abstractmethod
    def read_file(self, path: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def write_file(self, path: str, content: str) -> int:
        """Overwrites an existing file. Raises if it doesn't exist -- callers
        needing to create a new file must use create_file() instead."""
        raise NotImplementedError

    @abstractmethod
    def create_file(self, path: str, content: str) -> int:
        """Creates a new file. Raises if it already exists -- callers needing
        to modify an existing file must use write_file() instead."""
        raise NotImplementedError

    @abstractmethod
    def list_directory(self, path: str) -> list[DirectoryEntry]:
        raise NotImplementedError

    @abstractmethod
    def search_files(self, root: str, pattern: str) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def search_text(self, root: str, query: str, max_results: int) -> list[TextMatch]:
        raise NotImplementedError
