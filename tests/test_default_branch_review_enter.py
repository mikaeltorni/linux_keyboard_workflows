"""Tests for test_default_branch_review: enter scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



@pytest.mark.parametrize("blocked,key_name", [(True, "KEY_ENTER"), (False, "KEY_KPENTER")])
def test_enter_queues_once_then_closes_before_offering_blocker(deliveries, blocked, key_name):
    """Confirm the exact close once and leave an earlier delivery's session untouched.

    Parameters: deliveries - isolated remote and task worktrees; blocked - whether a prior review is missing;
        key_name - Enter key variant used to confirm.
    Returns: None.
    """
    print(f"deliveries={deliveries} blocked={blocked} key_name={key_name}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.code_review.models import ReviewSession
    from src.code_review.queued_review_hint import QueuedReviewHint
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, later, base, earlier_merge, later_merge = deliveries
    target, tip = (later, later_merge) if blocked else (earlier, earlier_merge)
    controller, overlay, *_ = _controller(target)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("selected", "note-1", str(target), "Managed", "codex", 1, "Selected",
                      source_project_path=str(primary), tmux_name="acc-selected")
    ]
    controller.job_coordinator = Mock()
    toast = Mock()
    timer = Mock()
    controller.queued_review_hint = QueuedReviewHint(toast, timer_factory=timer)
    controller.focus_queued_review = Mock()

    def complete(action, note_id, tmux_name):
        """Check approval is durable before closing the original task.

        Parameters: action - requested Notes action; note_id - original note; tmux_name - exact CLI target.
        Returns: successful completion.
        """
        print(f"action={action} note_id={note_id} tmux_name={tmux_name}")
        assert note_id == "note-1" and tmux_name == "acc-selected"
        assert tip in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
        assert _git(remote, "rev-parse", "refs/heads/master") == base
        toast.present_corner_toast.assert_not_called()
        print(True)
        return True

    controller._apply_confirmed_note = Mock(side_effect=complete)
    controller.open_for_title("Selected", tmux_name="acc-selected")
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = push or queue" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ESC)
    assert not controller.active
    controller.job_coordinator.enqueue.assert_not_called()
    controller._apply_confirmed_note.assert_not_called()
    assert tip not in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    controller.open_for_title("Selected", tmux_name="acc-selected")
    assert "Already reviewed" in overlay.last_text()
    assert "Enter = push or queue" in overlay.last_text()
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(getattr(ecodes, key_name))
    controller.handle_key(getattr(ecodes, key_name))
    assert not controller.active
    controller.job_coordinator.enqueue.assert_called_once()
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == "task_complete"
    request["work"](Mock())
    controller._apply_confirmed_note.assert_called_once()
    controller.focus_queued_review.assert_not_called()
    if blocked:
        assert str(earlier) in toast.present_corner_toast.call_args.args[0]
        assert timer.call_args.args[0] == 10.0
        assert controller.handle_queued_review_hint(ecodes.KEY_F5)
        controller.focus_queued_review.assert_called_once()
        assert [file.path for file in controller.workspace.files] == ["earlier.txt"]
        controller.handle_key(ecodes.KEY_RIGHT)
        controller.handle_key(ecodes.KEY_ESC)
    assert not controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert _git(remote, "rev-parse", "refs/heads/master") == tip
    controller._apply_confirmed_note.assert_called_once()
    print(None)
