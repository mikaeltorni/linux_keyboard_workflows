"""Regression coverage for the opt-in §d loaded-build status overlay."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

from src.devbuild_status import DevbuildStatus, DevbuildStatusNotifier, read_devbuild_status


def test_status_reports_loaded_commit_branch_and_worktree(monkeypatch, tmp_path):
    """Status comes from the app source tree, never the focused app cwd."""
    worktree = tmp_path / "phrase_automation"

    def fake_git(_root, *args):
        return {
            ("rev-parse", "--show-toplevel"): f"{worktree}\n",
            ("rev-parse", "--short=12", "HEAD"): "abc123def456\n",
            ("branch", "--show-current"): "feature/status\n",
        }[args]

    monkeypatch.setattr("src.devbuild_status._run_git", fake_git)
    status = read_devbuild_status(tmp_path / "source")

    assert status.render() == (
        "Loaded commit: abc123def456\n"
        "Branch: feature/status\n"
        "Worktree: phrase_automation"
    )


def test_notifier_uses_worker_and_bottom_center_overlay():
    """Git/overlay work stays off the evdev caller thread."""
    overlay = MagicMock()
    caller = threading.get_ident()
    worker_ids: list[int] = []

    def read_status(_root):
        worker_ids.append(threading.get_ident())
        return DevbuildStatus("abc123def456", "main", Path("/repo/worktree"))

    notifier = DevbuildStatusNotifier(
        overlay=overlay,
        project_root=Path("/repo/source"),
        status_reader=read_status,
    )
    notifier.show()
    for _ in range(100):
        if overlay.update.called:
            break
        threading.Event().wait(0.01)

    assert worker_ids and worker_ids[0] != caller
    overlay.set_color.assert_called_once_with("rgba(22, 78, 99, 0.94)")
    overlay.set_hover_dim_enabled.assert_called_once_with(True)
    overlay.set_position.assert_called_once_with("bottom-center")
    overlay.update.assert_called_once_with(
        "Loaded commit: abc123def456\nBranch: main\nWorktree: worktree"
    )
