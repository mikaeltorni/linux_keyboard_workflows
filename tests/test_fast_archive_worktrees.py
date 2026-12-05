"""End-to-end regression checks for the §zw archive command."""

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from src import app

# Coverage inventory:
# | Path or rejection | Saved case | Expected public observation |
# | zw binding and dispatch | test_zw_excludes_worktrees_when_cwd_is_projects | The configured command is dispatched from a projects cwd. |
# | Extra operand | test_zw_excludes_worktrees_when_cwd_is_projects | Argparse rejects the extra operand and no archive appears. |
# | Real archive contents | test_zw_excludes_worktrees_when_cwd_is_projects | Actual 7z omits .worktrees/** and keeps an ordinary project file. |
# Missing operands do not apply: this no-argument CLI command has no required operands.
# Empty and unknown commands are unchanged by this focused regression.


@pytest.mark.skipif(shutil.which("7z") is None, reason="7z not installed on PATH")
def test_zw_excludes_worktrees_when_cwd_is_projects(tmp_path, monkeypatch):
    """Verify the configured zw command omits .worktrees in a real archive.

    Parameters: tmp_path - isolated filesystem root; monkeypatch - scoped cwd, environment, and app-entrypoint overrides.

    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={object.__repr__(monkeypatch)}")
    config_path = Path(__file__).resolve().parents[1] / "default.json"
    bindings = json.loads(config_path.read_text(encoding="utf-8"))["bindings"]
    binding = next(item for item in bindings if item.get("sequence") == "zw")
    assert binding["action"] == "type_command"
    assert binding["command"] == "pa fast-archive-noworktrees"
    assert binding["append_enter"] is True

    projects = tmp_path / "projects"
    excluded_file = projects / ".worktrees" / "fixture" / "nested" / "worktree-only.txt"
    included_file = projects / "phrase_automation" / "project-only.txt"
    excluded_file.parent.mkdir(parents=True)
    included_file.parent.mkdir(parents=True)
    excluded_file.write_text("worktree payload", encoding="utf-8")
    included_file.write_text("project payload", encoding="utf-8")

    monkeypatch.chdir(projects)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    logger = Mock()
    monkeypatch.setattr(app, "resolve_project_dir", lambda: tmp_path)
    monkeypatch.setattr(app, "build_debug_logger", lambda *_args, **_kwargs: logger)

    monkeypatch.setattr(app.sys, "argv", ["pa", "fast-archive-noworktrees", "unexpected"])
    with pytest.raises(SystemExit) as extra_argument_error:
        app.main()
    assert extra_argument_error.value.code == 2
    assert list(tmp_path.glob("*-projects.7z")) == []

    monkeypatch.setattr(app.sys, "argv", ["pa", "fast-archive-noworktrees"])
    with pytest.raises(SystemExit) as command_result:
        app.main()
    assert command_result.value.code == 0
    archives = list(tmp_path.glob("*-projects.7z"))
    assert len(archives) == 1

    listing = subprocess.run(
        ["7z", "l", "-ba", str(archives[0])],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert ".worktrees" not in listing
    assert "worktree-only.txt" not in listing
    assert "project-only.txt" in listing
    print(None)
