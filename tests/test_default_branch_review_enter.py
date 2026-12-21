"""Tests for test_default_branch_review: enter scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def _session(target, primary):
    """Prepare a scoped review with an isolated job panel.
    Parameters: target - task checkout; primary - local default branch checkout.
    Returns: controller, overlay and completed note IDs.
    """
    print(f"target={target} primary={primary}")
    from unittest.mock import Mock
    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _controller

    controller, overlay, _, _, _, completed = _controller(target)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("selected", "note-1", str(target), "Managed", "codex", 1, "Selected",
                      source_project_path=str(primary), tmux_name="acc-selected")
    ]
    controller.job_coordinator = Mock()
    print("controller=<review> overlay=<test overlay> completed=[]")
    return controller, overlay, completed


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

    from src.code_review.queued_review_hint import QueuedReviewHint

    primary, remote, earlier, later, base, earlier_merge, later_merge = deliveries
    target, tip = (later, later_merge) if blocked else (earlier, earlier_merge)
    controller, overlay, _ = _session(target, primary)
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
    assert "Enter = push or queue" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ESC)
    assert not controller.active
    controller.job_coordinator.enqueue.assert_not_called()
    controller._apply_confirmed_note.assert_not_called()
    assert tip not in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    controller.open_for_title("Selected", tmux_name="acc-selected")
    controller.handle_key(ecodes.KEY_RIGHT)
    overlay.calls.clear()
    controller.handle_key(getattr(ecodes, key_name))
    assert not controller.active
    controller.handle_key(getattr(ecodes, key_name))
    from src.code_review.controller import VIBE_COMPLETE_OVERLAY_COLOR
    assert ("color", VIBE_COMPLETE_OVERLAY_COLOR) not in overlay.calls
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


@pytest.mark.parametrize("already_reviewed", [False, True])
def test_close_without_push(deliveries, already_reviewed):
    """Offer green confirmation only when opening a previously reviewed delivery.
    Parameters: deliveries - local Git fixture; already_reviewed - seed a saved approval.
    Returns: None.
    """
    print(f"deliveries=<local fixture> already_reviewed={already_reviewed}")
    from unittest.mock import Mock
    from evdev import ecodes
    from src.code_review.controller import VIBE_COMPLETE_OVERLAY_COLOR
    from src.notes.default_branch_review import record_default_review

    primary, remote, earlier, _, base, tip, _ = deliveries
    if already_reviewed:
        candidate, = build_session_review_candidates((earlier,))
        assert record_default_review(candidate)
    controller, overlay, completed = _session(earlier, primary)
    controller.open_for_title("Selected", tmux_name="acc-selected")
    if already_reviewed:
        assert "Already reviewed" in overlay.last_text()
        assert ("color", VIBE_COMPLETE_OVERLAY_COLOR) in overlay.calls
    else:
        controller.handle_key(ecodes.KEY_RIGHT)
    assert "Enter = push or queue" in overlay.last_text()
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(ecodes.KEY_C)
    assert not controller.active
    controller.job_coordinator.enqueue.assert_called_once()
    controller.job_coordinator.enqueue.call_args.kwargs["work"](Mock())
    assert completed == ["note-1"]
    assert tip not in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    print(None)

@pytest.mark.parametrize("change", ["cancel", "retarget"])
def test_delayed_verification_cannot_submit_stale_choice(deliveries, change):
    """Cancel or change the destination while acceptance is still queued.
    Parameters: deliveries - local Git fixture; change - intervening action.
    Returns: None.
    """
    print(f"deliveries=<local fixture> change={change}")
    from evdev import ecodes
    from src.code_review.controller import VIBE_COMPLETE_OVERLAY_COLOR

    primary, remote, earlier, _, base, tip, _ = deliveries
    controller, overlay, completed = _session(earlier, primary)
    controller.open_for_title("Selected", tmux_name="acc-selected")
    controller.handle_key(ecodes.KEY_RIGHT)
    overlay.calls.clear()
    pending = []
    controller.submit = pending.append
    controller.handle_key(ecodes.KEY_ENTER)
    assert pending
    if change == "cancel":
        controller.handle_key(ecodes.KEY_ESC)
    else:
        _git(primary, "remote", "set-url", "origin", str(primary.parent / "other"))
    while pending:
        pending.pop(0)()
    assert controller.active == (change == "retarget")
    if controller.active:
        assert "Push target changed" in overlay.last_text()
        assert "Enter = push or queue" not in overlay.last_text()
    assert ("color", VIBE_COMPLETE_OVERLAY_COLOR) not in overlay.calls
    controller.job_coordinator.enqueue.assert_not_called()
    assert not completed
    assert tip not in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    print(None)
