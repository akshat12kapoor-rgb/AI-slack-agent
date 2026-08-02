from unittest.mock import patch

from app.agent.prompts import _describe_workspace


def _settings(roots, excludes=None):
    from app.config.settings import Settings

    return Settings(workspace_roots=roots, workspace_excludes=excludes or [])


def test_names_the_configured_roots_so_the_model_does_not_guess_paths():
    with patch("app.agent.prompts.get_settings", return_value=_settings(["/srv/app/projects"])):
        described = _describe_workspace()

    assert "/srv/app/projects" in described
    assert "absolute paths" in described


def test_warns_against_the_paths_the_model_actually_guessed_live():
    with patch("app.agent.prompts.get_settings", return_value=_settings(["/srv/app/projects"])):
        described = _describe_workspace()

    for guess in ("'.'", "'~'"):
        assert guess in described


def test_lists_exclusions_when_configured():
    with patch(
        "app.agent.prompts.get_settings",
        return_value=_settings(["/srv/app/projects"], [".env", "secrets"]),
    ):
        described = _describe_workspace()

    assert ".env" in described
    assert "secrets" in described


def test_says_so_plainly_when_nothing_is_configured():
    with patch("app.agent.prompts.get_settings", return_value=_settings([])):
        described = _describe_workspace()

    assert "No workspace roots are configured" in described
