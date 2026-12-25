"""End-to-end regression checks for the §zw archive command."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.native_tools import run_pa

# Coverage inventory:
# | Path or rejection | Saved case | Expected public observation |
# | zw binding and dispatch | test_zw_excludes_worktrees_when_cwd_is_projects | The configured command is dispatched from a projects cwd. |
# | Extra operand | test_zw_excludes_worktrees_when_cwd_is_projects | Argparse rejects the extra operand and no archive appears. |
# | Real archive contents | test_zw_excludes_worktrees_when_cwd_is_projects | Actual 7z omits .worktrees/** and keeps an ordinary project file. |
# Missing operands do not apply: this no-argument CLI command has no required operands.
# Empty and unknown commands are unchanged by this focused regression.


@pytest.mark.skipif(shutil.which("7z") is None, reason="7z not installed on PATH")
def test_zw_excludes_worktrees_when_cwd_is_projects(tmp_path):
    """Verify the configured zw command omits .worktrees in a real archive.

    Parameters: tmp_path - isolated filesystem root.

    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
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

    cache = tmp_path / "cache"
    rejected = run_pa(projects, cache, "fast-archive-noworktrees", "unexpected")
    assert rejected.returncode == 2
    assert list(tmp_path.glob("*-projects.7z")) == []

    created = run_pa(projects, cache, "fast-archive-noworktrees")
    assert created.returncode == 0, created.stderr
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
