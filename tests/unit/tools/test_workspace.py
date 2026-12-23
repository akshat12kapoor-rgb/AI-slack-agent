import pytest

from app.tools.workspace import Workspace


def test_rejects_everything_when_no_roots_configured(tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("hi")

    with pytest.raises(PermissionError, match="No workspace roots"):
        Workspace([]).resolve(str(target))


def test_accepts_a_path_inside_the_root(tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("hi")

    assert Workspace([str(tmp_path)]).resolve(str(target)) == target.resolve()


def test_accepts_a_nested_path_inside_the_root(tmp_path):
    (tmp_path / "subdir").mkdir()
    target = tmp_path / "subdir" / "file.txt"
    target.write_text("hi")

    assert Workspace([str(tmp_path)]).resolve(str(target)) == target.resolve()


def test_accepts_the_root_itself(tmp_path):
    assert Workspace([str(tmp_path)]).resolve(str(tmp_path)) == tmp_path.resolve()


def test_rejects_a_path_outside_all_roots(tmp_path):
    outside = tmp_path.parent / "definitely-not-the-workspace"

    with pytest.raises(PermissionError, match="outside all configured workspace roots"):
        Workspace([str(tmp_path)]).resolve(str(outside))


def test_rejects_a_symlink_that_escapes_the_workspace(tmp_path):
    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_text("do not read me")
    escape_link = workspace_dir / "escape"
    escape_link.symlink_to(outside_secret)

    with pytest.raises(PermissionError, match="outside all configured workspace roots"):
        Workspace([str(workspace_dir)]).resolve(str(escape_link))


def test_accepts_a_path_matching_any_of_multiple_configured_roots(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()
    target = root_b / "file.txt"
    target.write_text("hi")

    workspace = Workspace([str(root_a), str(root_b)])

    assert workspace.resolve(str(target)) == target.resolve()


def test_roots_property_exposes_resolved_roots(tmp_path):
    workspace = Workspace([str(tmp_path)])

    assert workspace.roots == [tmp_path.resolve()]


def test_roots_property_returns_a_copy(tmp_path):
    workspace = Workspace([str(tmp_path)])

    workspace.roots.append(tmp_path / "sneaky")

    assert workspace.roots == [tmp_path.resolve()]


def test_resolve_relative_joins_against_the_base(tmp_path):
    base = tmp_path / "repo"
    base.mkdir()
    target = base / "notes.md"
    target.write_text("hi")

    assert Workspace([str(tmp_path)]).resolve_relative(base, "notes.md") == target.resolve()


def test_resolve_relative_rejects_a_traversal_that_escapes_the_workspace(tmp_path):
    base = tmp_path / "repo"
    base.mkdir()
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret")

    with pytest.raises(PermissionError, match="outside all configured workspace roots"):
        Workspace([str(tmp_path)]).resolve_relative(base, f"../../{outside.name}")


def test_resolve_relative_allows_traversal_that_stays_inside_the_workspace(tmp_path):
    base = tmp_path / "repo"
    base.mkdir()
    sibling = tmp_path / "sibling.txt"
    sibling.write_text("fine")

    assert Workspace([str(tmp_path)]).resolve_relative(base, "../sibling.txt") == sibling.resolve()


def test_get_workspace_reads_configured_roots(tmp_path, monkeypatch):
    from app.config.settings import Settings
    from app.tools import workspace as workspace_module

    get_workspace = workspace_module.get_workspace
    get_workspace.cache_clear()
    monkeypatch.setattr(
        workspace_module, "get_settings", lambda: Settings(workspace_roots=[str(tmp_path)])
    )
    try:
        assert get_workspace().roots == [tmp_path.resolve()]
    finally:
        get_workspace.cache_clear()


# --- exclusions (deny beats allow) ------------------------------------------


def test_no_excludes_by_default_in_the_value_object(tmp_path):
    (tmp_path / ".env").write_text("SECRET=1")

    assert Workspace([str(tmp_path)]).resolve(str(tmp_path / ".env")).name == ".env"


def test_excluded_filename_is_denied_inside_an_allowed_root(tmp_path):
    (tmp_path / ".env").write_text("GROQ_API_KEY=real-key")

    with pytest.raises(PermissionError, match="workspace exclusion"):
        Workspace([str(tmp_path)], excludes=[".env"]).resolve(str(tmp_path / ".env"))


def test_excluded_directory_denies_everything_beneath_it(tmp_path):
    secrets = tmp_path / "project" / "secrets"
    secrets.mkdir(parents=True)
    (secrets / "token.json").write_text("{}")

    with pytest.raises(PermissionError, match="workspace exclusion"):
        Workspace([str(tmp_path)], excludes=["secrets"]).resolve(str(secrets / "token.json"))


def test_exclusion_applies_at_any_depth(tmp_path):
    nested = tmp_path / "a" / "b" / "c" / "secrets"
    nested.mkdir(parents=True)
    (nested / "key.pem").write_text("x")

    with pytest.raises(PermissionError, match="workspace exclusion"):
        Workspace([str(tmp_path)], excludes=["secrets"]).resolve(str(nested / "key.pem"))


def test_glob_patterns_are_supported(tmp_path):
    (tmp_path / ".env.local").write_text("x")
    workspace = Workspace([str(tmp_path)], excludes=[".env", ".env.*"])

    with pytest.raises(PermissionError, match="workspace exclusion"):
        workspace.resolve(str(tmp_path / ".env.local"))


def test_a_symlink_pointing_at_an_excluded_file_is_denied(tmp_path):
    # The exclusion is checked on the *resolved* path, so an innocuous-looking
    # name can't be used to reach an excluded one.
    (tmp_path / ".env").write_text("GROQ_API_KEY=real-key")
    link = tmp_path / "harmless.txt"
    link.symlink_to(tmp_path / ".env")

    with pytest.raises(PermissionError, match="workspace exclusion"):
        Workspace([str(tmp_path)], excludes=[".env"]).resolve(str(link))


def test_non_excluded_siblings_remain_reachable(tmp_path):
    project = tmp_path / "finance_tracker"
    project.mkdir()
    (project / "main.py").write_text("print('hi')")
    (tmp_path / ".env").write_text("SECRET=1")

    workspace = Workspace([str(tmp_path)], excludes=[".env", "secrets"])

    assert workspace.resolve(str(project / "main.py")) == (project / "main.py").resolve()


def test_resolve_relative_also_enforces_exclusions(tmp_path):
    repo = tmp_path / "repo"
    (repo / "secrets").mkdir(parents=True)
    (repo / "secrets" / "token.json").write_text("{}")

    with pytest.raises(PermissionError, match="workspace exclusion"):
        Workspace([str(tmp_path)], excludes=["secrets"]).resolve_relative(repo, "secrets/token.json")


def test_excludes_property_returns_a_copy(tmp_path):
    workspace = Workspace([str(tmp_path)], excludes=[".env"])

    workspace.excludes.append("sneaky")

    assert workspace.excludes == [".env"]


def test_get_workspace_passes_configured_excludes(tmp_path, monkeypatch):
    from app.config.settings import Settings
    from app.tools import workspace as workspace_module

    get_workspace = workspace_module.get_workspace
    get_workspace.cache_clear()
    monkeypatch.setattr(
        workspace_module,
        "get_settings",
        lambda: Settings(workspace_roots=[str(tmp_path)], workspace_excludes=[".env"]),
    )
    try:
        assert get_workspace().excludes == [".env"]
    finally:
        get_workspace.cache_clear()


def test_default_settings_exclude_credentials():
    from app.config.settings import Settings

    excludes = Settings().workspace_excludes
    assert ".env" in excludes
    assert "secrets" in excludes


# --- relative paths resolve against the root, not the process CWD -----------


def test_relative_path_resolves_against_the_root(tmp_path):
    project = tmp_path / "my-project"
    project.mkdir()
    (project / "main.py").write_text("x")

    resolved = Workspace([str(tmp_path)]).resolve("my-project/main.py")

    assert resolved == (project / "main.py").resolve()


def test_dot_means_the_root_rather_than_a_rejection(tmp_path):
    # '.' previously resolved against the process CWD (/srv/app), which is never
    # a root, so the model's most natural guess always failed.
    assert Workspace([str(tmp_path)]).resolve(".") == tmp_path.resolve()


def test_relative_traversal_out_of_the_root_is_still_rejected(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside.txt").write_text("secret")

    with pytest.raises(PermissionError, match="outside all configured workspace roots"):
        Workspace([str(root)]).resolve("../outside.txt")


def test_relative_path_prefers_a_root_where_it_exists(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    (root_a / "only-in-b").mkdir(parents=True)
    (root_b / "only-in-b").mkdir(parents=True)
    (root_b / "only-in-b" / "f.txt").write_text("x")

    resolved = Workspace([str(root_a), str(root_b)]).resolve("only-in-b/f.txt")

    assert resolved == (root_b / "only-in-b" / "f.txt").resolve()


def test_tilde_is_not_silently_expanded_into_the_workspace(tmp_path):
    with pytest.raises(PermissionError):
        Workspace([str(tmp_path)]).resolve("~/secrets.txt")


def test_relative_path_still_honours_exclusions(tmp_path):
    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / ".env").write_text("KEY=1")

    with pytest.raises(PermissionError, match="workspace exclusion"):
        Workspace([str(tmp_path)], excludes=[".env"]).resolve("proj/.env")


# --- projects listing -------------------------------------------------------


def test_projects_lists_top_level_directories(tmp_path):
    (tmp_path / "alpha").mkdir()
    (tmp_path / "beta").mkdir()
    (tmp_path / "loose_file.txt").write_text("x")

    assert Workspace([str(tmp_path)]).projects() == ["alpha", "beta"]


def test_projects_skips_dotfiles_and_excluded_names(tmp_path):
    (tmp_path / "alpha").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "secrets").mkdir()

    assert Workspace([str(tmp_path)], excludes=["secrets"]).projects() == ["alpha"]


def test_projects_respects_the_limit(tmp_path):
    for i in range(10):
        (tmp_path / f"p{i}").mkdir()

    assert len(Workspace([str(tmp_path)]).projects(limit=3)) == 3


def test_projects_is_empty_when_no_roots_configured():
    assert Workspace([]).projects() == []


# --- the per-tool schema hint -----------------------------------------------


def test_describe_workspace_for_tools_names_the_root(tmp_path, monkeypatch):
    from app.config.settings import Settings
    from app.tools import workspace as workspace_module

    workspace_module.get_workspace.cache_clear()
    monkeypatch.setattr(
        workspace_module, "get_settings", lambda: Settings(workspace_roots=[str(tmp_path)])
    )
    try:
        hint = workspace_module.describe_workspace_for_tools()
        assert str(tmp_path) in hint
        assert "relative to the workspace root" in hint
    finally:
        workspace_module.get_workspace.cache_clear()


def test_filesystem_and_git_schemas_carry_the_workspace_hint(tmp_path, monkeypatch):
    from app.config.settings import Settings
    from app.tools import workspace as workspace_module
    from app.tools.filesystem.filesystem_tools import ReadFileTool
    from app.tools.git.git_tools import StatusTool

    workspace_module.get_workspace.cache_clear()
    monkeypatch.setattr(
        workspace_module, "get_settings", lambda: Settings(workspace_roots=[str(tmp_path)])
    )
    try:
        for tool in (ReadFileTool(None), StatusTool(None)):
            description = tool.to_ollama_schema()["function"]["description"]
            assert str(tmp_path) in description, f"{tool.name} schema lacks the workspace root"
    finally:
        workspace_module.get_workspace.cache_clear()


# --- exclusions ignore case -------------------------------------------------


@pytest.mark.parametrize(
    "path", ["proj/.ENV", "proj/.Env.Local", "proj/SECRETS/token.json", "proj/.GIT/config"]
)
def test_exclusions_ignore_case(tmp_path, path):
    # macOS filesystems are case-insensitive, so '.ENV' opens '.env'. Holds even
    # where no such file exists, so it is testable on case-sensitive systems too.
    workspace = Workspace([str(tmp_path)], excludes=[".env", ".env.*", "secrets", ".git"])

    with pytest.raises(PermissionError, match="workspace exclusion"):
        workspace.resolve(path)


def test_uppercase_exclude_pattern_blocks_lowercase_name(tmp_path):
    with pytest.raises(PermissionError, match="workspace exclusion"):
        Workspace([str(tmp_path)], excludes=["SECRETS"]).resolve("secrets/token.json")


def test_allows_reports_whether_resolve_would_accept_a_path(tmp_path):
    workspace = Workspace([str(tmp_path)], excludes=[".env"])

    assert workspace.allows(tmp_path / "main.py") is True
    assert workspace.allows(tmp_path / ".env") is False
    assert workspace.allows(tmp_path.parent / "outside.txt") is False
