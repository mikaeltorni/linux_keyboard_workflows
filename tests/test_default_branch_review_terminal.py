"""Tests for test_default_branch_review: terminal scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def test_terminal_review_keys_queue_and_publish_after_preceding_review(deliveries, monkeypatch):
    """Drive exact selection, push request and earlier approval through one overlay.

    Parameters: deliveries - isolated origin and worktrees; monkeypatch - ACC status isolation.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch}")
    import subprocess
    from unittest.mock import Mock

    from evdev import ecodes

    from src.hotkey import notes_mode_push
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, later, base, _earlier_merge, later_merge = deliveries
    monkeypatch.setattr(notes_mode_push, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-later", "worktree_path": str(later),
                     "project_path": str(primary), "review_worktrees": [str(later)]}],
    })
    monkeypatch.setattr(notes_mode_push, "snapshot_is_fresh", lambda _: True)
    controller, overlay, _state, _repository, _cursor, _completed = _controller(later)
    controller.repository = GitReviewRepository()
    from src.code_review.queued_review_hint import QueuedReviewHint

    toast = Mock()
    controller.queued_review_hint = QueuedReviewHint(toast)
    controller.focus_queued_review = Mock()
    notes = notes_mode_push.NotesPushMixin()
    notes.active = False
    notes.review_controller = controller
    notes._unpushed_push_runner = subprocess.run
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._notify_unpushed_push = Mock()

    notes.open_acc_session_review("acc-later")
    assert [file.path for file in controller.workspace.files] == ["later.txt"]
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_P)
    assert "Push queued" in toast.present_corner_toast.call_args.args[0]
    assert _git(remote, "rev-parse", "refs/heads/master") == base

    assert controller.handle_queued_review_hint(ecodes.KEY_F5)
    controller.focus_queued_review.assert_called_once()
    assert controller.workspace.root == earlier
    assert [file.path for file in controller.workspace.files] == ["earlier.txt"]
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    toast_calls = toast.present_corner_toast.call_count
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "reviewed" in overlay.last_text()
    assert _git(remote, "rev-parse", "refs/heads/master") == later_merge
    assert toast.present_corner_toast.call_count == toast_calls
    print(None)
