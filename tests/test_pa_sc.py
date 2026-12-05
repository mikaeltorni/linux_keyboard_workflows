"""Regression tests for the ``pa sc`` current-directory shortcut command."""

import sys
from unittest.mock import MagicMock

import pytest

import src.app as app
from src.cli import CLIArgumentsParser, handle_project_shortcut
from src.hotkey_binding import HotkeyBinding


def _directory_binding(sequence: str, path: str) -> HotkeyBinding:
    """Build a change-directory binding for the focused CLI tests."""
    return HotkeyBinding(
        sequence=sequence,
        action="change_directory",
        description=f"Open {sequence}",
        path=path,
    )


def test_sc_command_is_registered(monkeypatch):
    """The short ``sc`` command parses as Phrase Automation shortcut lookup."""
    monkeypatch.setattr(sys, "argv", ["pa", "sc"])

    args = CLIArgumentsParser(logger=MagicMock()).parse()

    assert args.command == "sc"


def test_handle_project_shortcut_selects_deepest_matching_directory(
    tmp_path, monkeypatch, capsys
):
    """A nested project binding wins over a broader parent binding."""
    project = tmp_path / "projects" / "webar-demo"
    nested = project / "src"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)
    bindings = [
        _directory_binding("w", str(tmp_path / "projects")),
        _directory_binding("kwad", str(project)),
    ]

    handle_project_shortcut(bindings, logger=MagicMock())

    assert capsys.readouterr().out == "kwad\n"


def test_handle_project_shortcut_expands_environment_paths(tmp_path, monkeypatch, capsys):
    """Configured ``$HOME`` paths match the same way directory actions do."""
    project = tmp_path / "projects" / "webar-demo"
    project.mkdir(parents=True)
    monkeypatch.setenv("PA_TEST_HOME", str(tmp_path))
    monkeypatch.chdir(project)

    handle_project_shortcut(
        [_directory_binding("kwad", "$PA_TEST_HOME/projects/webar-demo")]
    )

    assert capsys.readouterr().out == "kwad\n"


def test_handle_project_shortcut_reports_missing_binding(tmp_path, monkeypatch, capsys):
    """A directory without a configured ancestor fails clearly on stderr."""
    project = tmp_path / "unbound"
    project.mkdir()
    monkeypatch.chdir(project)

    with pytest.raises(SystemExit) as excinfo:
        handle_project_shortcut([_directory_binding("kwad", str(tmp_path / "other"))])

    assert excinfo.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"no configured shortcut for {project}" in captured.err


def test_app_dispatches_sc_with_loaded_bindings(tmp_path, monkeypatch, capsys):
    """The public ``pa sc`` entry point loads settings and exits cleanly."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["pa", "sc"])
    monkeypatch.setattr(app, "resolve_project_dir", lambda: tmp_path)
    monkeypatch.setattr(app, "build_debug_logger", lambda *args, **kwargs: MagicMock())
    settings = MagicMock()
    settings.get_bindings.return_value = [_directory_binding("kwad", str(tmp_path))]

    def load_settings(logger):
        """Simulate a config warning emitted while bindings are loaded."""
        print("config warning")
        return settings

    monkeypatch.setattr(app, "HotkeySettings", load_settings)

    with pytest.raises(SystemExit) as excinfo:
        app.main()

    assert excinfo.value.code == 0
    captured = capsys.readouterr()
    assert captured.out == "kwad\n"
    assert captured.err == "config warning\n"
