from pydantic import BaseModel, Field


class ReadFileArgs(BaseModel):
    path: str = Field(description="Path to the file, within a configured workspace root")


class FileContent(BaseModel):
    path: str
    content: str


class WriteFileArgs(BaseModel):
    path: str = Field(description="Path to an existing file to overwrite, within a configured workspace root")
    content: str = Field(description="New full content of the file (replaces the existing content)")


class CreateFileArgs(BaseModel):
    path: str = Field(description="Path to a new file that must not already exist")
    content: str = Field(default="", description="Initial content of the new file")


class WriteResult(BaseModel):
    path: str
    bytes_written: int


class ListDirectoryArgs(BaseModel):
    path: str = Field(default=".", description="Directory to list, within a configured workspace root")


class DirectoryEntry(BaseModel):
    name: str
    path: str
    is_dir: bool
    size_bytes: int | None = None


class DirectoryListing(BaseModel):
    path: str
    entries: list[DirectoryEntry]


class SearchFilesArgs(BaseModel):
    root: str = Field(default=".", description="Directory to search under, within a configured workspace root")
    pattern: str = Field(description="Glob pattern, e.g. '*.py' or '**/*.md'")


class FileMatchList(BaseModel):
    paths: list[str]


class SearchTextArgs(BaseModel):
    root: str = Field(default=".", description="Directory to search under, within a configured workspace root")
    query: str = Field(description="Plain substring to search for within files")
    max_results: int = Field(default=50, description="Maximum number of matching lines to return")


class TextMatch(BaseModel):
    path: str
    line_number: int
    line: str


class TextMatchList(BaseModel):
    matches: list[TextMatch]
