"""Tests for the non-waiting Cursor handoff launcher."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.code_review.cursor import CursorLaunchError, launch_cursor


def test_launch_cursor_uses_goto_without_waiting(monkeypatch, tmp_path):
    """Check asynchronous launch.
    Parameters: monkeypatch - overrides; tmp_path - test directory.
    Returns: None.
    """
    print(f"{monkeypatch=} {tmp_path=}")
    target = tmp_path / "src" / "app.py"
    target.parent.mkdir()
    (tmp_path / ".git").mkdir()
    target.write_text("line\n", encoding="utf-8")
    process = MagicMock(pid=4321)
    popen = MagicMock(return_value=process)
    monkeypatch.setattr("src.code_review.cursor.shutil.which", lambda name: "/opt/cursor" if name == "cursor" else None)
    monkeypatch.setattr("src.code_review.cursor.subprocess.Popen", popen)

    assert launch_cursor(target, 7) is process
    argv = popen.call_args.args[0]
    assert argv == ["/opt/cursor", str(tmp_path), "--goto", f"{target}:7:1"]
    assert popen.call_args.kwargs["start_new_session"] is True
    assert "wait" not in dir(process) or not process.wait.called
    print(None)


def test_launch_cursor_reports_missing_cli(monkeypatch):
    """Check missing CLI.
    Parameters: monkeypatch - overrides.
    Returns: None.
    """
    print(f"{monkeypatch=}")
    monkeypatch.setattr("src.code_review.cursor.shutil.which", lambda _name: None)

    with pytest.raises(CursorLaunchError, match="was not found"):
        launch_cursor(Path("/repo/app.py"), 1)
    print(None)
