import pytest

from app.tools.sandbox import resolve_within_workspace


def test_rejects_everything_when_no_roots_configured(tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("hi")

    with pytest.raises(PermissionError, match="No workspace roots"):
        resolve_within_workspace(str(target), [])


def test_accepts_a_path_inside_the_root(tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("hi")

    resolved = resolve_within_workspace(str(target), [str(tmp_path)])

    assert resolved == target.resolve()


def test_accepts_a_relative_path_inside_the_root(tmp_path):
    (tmp_path / "subdir").mkdir()
    target = tmp_path / "subdir" / "file.txt"
    target.write_text("hi")

    resolved = resolve_within_workspace(str(target), [str(tmp_path)])

    assert resolved == target.resolve()


def test_accepts_the_root_itself(tmp_path):
    resolved = resolve_within_workspace(str(tmp_path), [str(tmp_path)])
    assert resolved == tmp_path.resolve()


def test_rejects_a_path_outside_all_roots(tmp_path):
    outside = tmp_path.parent / "definitely-not-the-workspace"

    with pytest.raises(PermissionError, match="outside all configured workspace roots"):
        resolve_within_workspace(str(outside), [str(tmp_path)])


def test_rejects_a_symlink_that_escapes_the_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_text("do not read me")
    escape_link = workspace / "escape"
    escape_link.symlink_to(outside_secret)

    with pytest.raises(PermissionError, match="outside all configured workspace roots"):
        resolve_within_workspace(str(escape_link), [str(workspace)])


def test_accepts_a_path_matching_any_of_multiple_configured_roots(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()
    target = root_b / "file.txt"
    target.write_text("hi")

    resolved = resolve_within_workspace(str(target), [str(root_a), str(root_b)])

    assert resolved == target.resolve()
