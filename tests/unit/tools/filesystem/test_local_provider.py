import pytest

from app.tools.filesystem.providers.local_provider import LocalFilesystemProvider
from app.tools.workspace import Workspace


@pytest.fixture
def provider(tmp_path):
    return LocalFilesystemProvider(Workspace([str(tmp_path)]))


def test_read_file_returns_contents(tmp_path, provider):
    (tmp_path / "hello.txt").write_text("hello world")

    assert provider.read_file(str(tmp_path / "hello.txt")) == "hello world"


def test_read_file_missing_raises(tmp_path, provider):
    with pytest.raises(FileNotFoundError):
        provider.read_file(str(tmp_path / "missing.txt"))


def test_write_file_overwrites_existing_file(tmp_path, provider):
    target = tmp_path / "hello.txt"
    target.write_text("old")

    bytes_written = provider.write_file(str(target), "new content")

    assert target.read_text() == "new content"
    assert bytes_written == len("new content")


def test_write_file_missing_target_raises(tmp_path, provider):
    with pytest.raises(FileNotFoundError, match="create_file"):
        provider.write_file(str(tmp_path / "missing.txt"), "content")


def test_create_file_writes_new_file(tmp_path, provider):
    target = tmp_path / "new.txt"

    provider.create_file(str(target), "brand new")

    assert target.read_text() == "brand new"


def test_create_file_creates_missing_parent_directories(tmp_path, provider):
    # There is no create_directory tool, so without this a new project can never
    # be scaffolded -- 'MyProject/src/main.py' has nowhere to land.
    target = tmp_path / "MyProject" / "src" / "main.py"

    provider.create_file(str(target), "print('hi')")

    assert target.read_text() == "print('hi')"


def test_create_file_cannot_create_parents_outside_the_workspace(tmp_path, provider):
    outside = tmp_path.parent / "escaped" / "file.txt"

    with pytest.raises(PermissionError):
        provider.create_file(str(outside), "x")
    assert not outside.parent.exists()


def test_create_file_existing_target_raises(tmp_path, provider):
    target = tmp_path / "existing.txt"
    target.write_text("already here")

    with pytest.raises(FileExistsError, match="write_file"):
        provider.create_file(str(target), "overwrite attempt")


def test_list_directory_returns_files_and_dirs(tmp_path, provider):
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "subdir").mkdir()

    entries = provider.list_directory(str(tmp_path))

    names = {e.name: e for e in entries}
    assert names["a.txt"].is_dir is False
    assert names["a.txt"].size_bytes == 1
    assert names["subdir"].is_dir is True
    assert names["subdir"].size_bytes is None


def test_search_files_matches_glob_pattern(tmp_path, provider):
    (tmp_path / "a.py").write_text("")
    (tmp_path / "b.txt").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.py").write_text("")

    matches = provider.search_files(str(tmp_path), "**/*.py")

    assert set(matches) == {str(tmp_path / "a.py"), str(tmp_path / "sub" / "c.py")}


def test_search_text_finds_matching_lines(tmp_path, provider):
    (tmp_path / "a.txt").write_text("first line\nTODO: fix this\nlast line\n")
    (tmp_path / "b.txt").write_text("nothing interesting here\n")

    matches = provider.search_text(str(tmp_path), "TODO", max_results=50)

    assert len(matches) == 1
    assert matches[0].path == str(tmp_path / "a.txt")
    assert matches[0].line_number == 2
    assert matches[0].line == "TODO: fix this"


def test_search_text_respects_max_results(tmp_path, provider):
    (tmp_path / "a.txt").write_text("\n".join(f"TODO {i}" for i in range(10)))

    matches = provider.search_text(str(tmp_path), "TODO", max_results=3)

    assert len(matches) == 3


def test_path_outside_workspace_root_is_rejected(tmp_path, provider):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret")

    with pytest.raises(PermissionError):
        provider.read_file(str(outside))


# --- searches must not reach what read_file refuses -------------------------


@pytest.fixture
def guarded(tmp_path):
    """A root holding one readable file, several excluded ones, and a symlink
    that points outside the root."""
    root = tmp_path / "root"
    (root / "secrets").mkdir(parents=True)
    (root / "main.py").write_text("KEY = 'public'")
    (root / ".env").write_text("KEY=hidden")
    (root / "secrets" / "token.json").write_text("KEY hidden")
    outside = tmp_path / "outside.txt"
    outside.write_text("KEY outside")
    (root / "link.txt").symlink_to(outside)
    (root / "env-link.txt").symlink_to(root / ".env")
    return LocalFilesystemProvider(Workspace([str(root)], excludes=[".env", "secrets"]))


def test_search_text_skips_excluded_files_and_escaping_symlinks(guarded):
    matches = guarded.search_text(".", "KEY", max_results=50)

    assert [match.line for match in matches] == ["KEY = 'public'"]


@pytest.mark.parametrize("pattern", ["**/*", "*", ".env", "secrets/*", "../*"])
def test_search_files_skips_excluded_files_and_escapes(guarded, pattern):
    found = {match.rsplit("/", 1)[-1] for match in guarded.search_files(".", pattern)}

    assert found <= {"main.py"}
