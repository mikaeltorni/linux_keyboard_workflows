"""Review actions exercised through the keyboard controller."""

from dataclasses import replace

import pytest
from evdev import ecodes

from src.code_review.repository import GitReviewRepository
from tests.test_acc_terminal_review import _git

from tests.test_code_review_controller import _controller


def test_jump_to_selected_agent(tmp_path, monkeypatch):
    """Focus the selected session asynchronously and recover when it disappears.
    Parameters: tmp_path - isolated checkout; monkeypatch - desktop substitutes.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    jobs, calls = [], []
    review, overlay, *_ = _controller(tmp_path, submit=jobs.append)
    first, second = review.session_provider()
    sessions = [replace(first, tmux_name="acc-first"), replace(second, tmux_name="acc-second")]
    review.set_session_provider(lambda: sessions)
    monkeypatch.setattr("src.notes.workspace_runtime.resolve_tmux_kitty_platform_window_id",
                        lambda name, **kw: calls.append(name) or 42)
    monkeypatch.setattr("src.notes.workspace_monitor_placement.activate_window",
                        lambda window, **kw: calls.append(window) or True)
    review.open()
    while jobs:
        jobs.pop(0)()
    review.handle_key(ecodes.KEY_A, ctrl_down=True)
    assert review.active and not calls
    review.handle_key(ecodes.KEY_A)
    assert not calls and jobs
    while jobs:
        jobs.pop(0)()
    assert calls == ["acc-first", "42"]
    assert not review.active and review.return_to_review()
    sessions.clear()
    review.handle_key(ecodes.KEY_A)
    while jobs:
        jobs.pop(0)()
    assert review.active and "Cannot focus" in overlay.last_text()
    assert calls == ["acc-first", "42"]
    print(None)


@pytest.mark.parametrize("change", ["modified", "deleted", "renamed", "dirty", "stale", "hook"])
def test_decline_one_file(tmp_path, change):
    """Revert one task file, preserving unrelated staged content and refusing drift.
    Parameters: tmp_path - temporary Git parent; change - file operation or failure.
    Returns: None.
    """
    print(f"{tmp_path=} {change=}")
    source, root = tmp_path / "source", tmp_path / "task"
    source.mkdir()
    _git(source, "init", "-b", "main")
    _git(source, "config", "core.hooksPath", str(source / ".git/hooks"))
    _git(source, "config", "user.name", "Test")
    _git(source, "config", "user.email", "test@example.com")
    (source / "a.txt").write_text("base\n")
    _git(source, "add", ".")
    _git(source, "commit", "-m", "base")
    _git(source, "worktree", "add", "-b", "task", str(root))
    target = root / "a.txt"
    if change == "deleted":
        target.unlink()
    elif change == "renamed":
        target.rename(root / "b.txt")
    else:
        target.write_text("changed\n")
    (root / "z.txt").write_text("other\n")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "task")
    (root / "z.txt").write_text("staged\n")
    _git(root, "add", "z.txt")
    review, overlay, *_ = _controller(root)
    review.repository = GitReviewRepository()
    review.open_for_note("note-1")
    review.handle_key(ecodes.KEY_D)
    assert "Enter" in overlay.last_text() and "Decline" in overlay.last_text()
    if change == "dirty":
        target.write_text("private\n")
    elif change == "stale":
        _git(root, "commit", "--allow-empty", "--only", "-m", "later")
    elif change == "hook":
        hook = source / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
    head = _git(root, "rev-parse", "HEAD")
    review.handle_key(ecodes.KEY_ENTER)
    if change in ("dirty", "stale", "hook"):
        assert "Cannot decline" in overlay.last_text()
        assert _git(root, "rev-parse", "HEAD") == head
        assert target.read_text() == ("private\n" if change == "dirty" else "changed\n")
    else:
        assert _git(root, "rev-parse", "HEAD^") == head
        assert target.read_text() == "base\n" and not (root / "b.txt").exists()
        assert [file.path for file in review.workspace.files] == ["z.txt"]
    assert _git(root, "show", "HEAD:z.txt") == "other"
    assert _git(root, "show", ":z.txt") == "staged"
    assert _git(root, "diff", "--cached", "--name-only") == "z.txt"
    print(None)
