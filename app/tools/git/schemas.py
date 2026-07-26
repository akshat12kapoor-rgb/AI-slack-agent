from datetime import datetime

from pydantic import BaseModel, Field


class RepoPathArgs(BaseModel):
    repo_path: str = Field(description="Path to the git repository, within a configured workspace root")


class GitStatusEntry(BaseModel):
    path: str
    status: str


class GitStatusResult(BaseModel):
    branch: str
    entries: list[GitStatusEntry]


class DiffArgs(BaseModel):
    repo_path: str = Field(description="Path to the git repository, within a configured workspace root")
    staged: bool = Field(default=False, description="True to diff the staged (index) changes instead of the working tree")


class DiffResult(BaseModel):
    diff: str


class LogArgs(BaseModel):
    repo_path: str = Field(description="Path to the git repository, within a configured workspace root")
    max_count: int = Field(default=10, description="Maximum number of commits to return, most recent first")


class GitCommitInfo(BaseModel):
    sha: str
    author: str
    date: datetime
    message: str


class LogResult(BaseModel):
    commits: list[GitCommitInfo]


class BranchResult(BaseModel):
    current: str
    branches: list[str]


class StageArgs(BaseModel):
    repo_path: str = Field(description="Path to the git repository, within a configured workspace root")
    paths: list[str] = Field(description="File paths to stage, relative to repo_path")


class StageResult(BaseModel):
    staged: list[str]


class CommitArgs(BaseModel):
    repo_path: str = Field(description="Path to the git repository, within a configured workspace root")
    message: str = Field(description="Commit message")


class CommitResult(BaseModel):
    sha: str
    message: str
