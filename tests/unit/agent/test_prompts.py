from unittest.mock import patch

from app.agent.prompts import _describe_workspace
from app.tools.workspace import Workspace


def test_names_the_configured_root_so_the_model_does_not_guess_paths(tmp_path):
    with patch("app.agent.prompts.get_workspace", return_value=Workspace([str(tmp_path)])):
        described = _describe_workspace()

    assert str(tmp_path) in described


def test_tells_the_model_paths_are_relative_to_the_root(tmp_path):
    with patch("app.agent.prompts.get_workspace", return_value=Workspace([str(tmp_path)])):
        described = _describe_workspace()

    assert "relative to that root" in described
    # The exact strings the model actually guessed live.
    for guess in ("'~'", "'.'", "Desktop"):
        assert guess in described


def test_lists_the_available_projects_by_name(tmp_path):
    (tmp_path / "finance_tracker").mkdir()
    (tmp_path / "stemstudio").mkdir()

    with patch("app.agent.prompts.get_workspace", return_value=Workspace([str(tmp_path)])):
        described = _describe_workspace()

    assert "finance_tracker" in described
    assert "stemstudio" in described


def test_excluded_directories_are_not_advertised_as_projects(tmp_path):
    (tmp_path / "real_project").mkdir()
    (tmp_path / "secrets").mkdir()

    workspace = Workspace([str(tmp_path)], excludes=["secrets"])
    with patch("app.agent.prompts.get_workspace", return_value=workspace):
        described = _describe_workspace()

    assert "real_project" in described
    assert "The projects currently in the workspace are: real_project." in described


def test_states_exclusions_and_forbids_working_around_them(tmp_path):
    workspace = Workspace([str(tmp_path)], excludes=[".env", "secrets"])
    with patch("app.agent.prompts.get_workspace", return_value=workspace):
        described = _describe_workspace()

    assert ".env" in described
    assert "work around" in described
    # Untrusted content (a file or email) must not be able to talk it into this.
    assert "email" in described


def test_says_so_plainly_when_nothing_is_configured():
    with patch("app.agent.prompts.get_workspace", return_value=Workspace([])):
        described = _describe_workspace()

    assert "No workspace roots are configured" in described
