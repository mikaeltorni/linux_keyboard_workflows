"""Tests for test_default_branch_review: changed scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



@pytest.mark.parametrize("interleaved,resume", [(False, False), (True, False), (True, True)])
def test_changed_merge_offers_committed_review_before_push(deliveries, interleaved, resume):
    """Review both versions of one file in a single scoped overlay before queueing.
    Parameters: deliveries - isolated worktrees; interleaved - insert another merge; resume - reopen midway.
    Returns: None.
    """
    print(f"deliveries={deliveries} interleaved={interleaved} resume={resume}")
    from unittest.mock import Mock
    from evdev import ecodes
    from src.code_review.models import ReviewSession
    from src.code_review.state import ReviewStateStore
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, _, base, earlier_merge, _ = deliveries
    if interleaved:
        (earlier / "earlier.txt").write_text("earlier change\nfollow-up\n")
        _git(earlier, "commit", "-am", "follow-up")
        _git(primary, "merge", "--no-ff", "earlier")
        expected = "+follow-up"
    else:
        _git(primary, "reset", "--hard", earlier_merge)
        (earlier / "earlier.txt").write_text("revised\n")
        _git(earlier, "commit", "-am", "revise earlier")
        _git(primary, "merge", "--no-ff", "--no-commit", "earlier")
        (primary / "earlier.txt").write_text("different integration result\n")
        _git(primary, "commit", "-am", "resolve during integration")
        expected = "+different integration result"
    tip = _git(primary, "rev-parse", "HEAD")
    controller, overlay, _, _, cursor, _ = _controller(earlier)
    controller.state_store = ReviewStateStore(primary.parent / "cursor.json")
    controller.repository = GitReviewRepository()
    controller.job_coordinator = Mock()
    session = ReviewSession(
        "earlier", "note-1", str(earlier), "Managed", "codex", 1, "Earlier task",
        source_project_path=str(primary), tmux_name="acc-earlier",
    )
    controller.session_provider = lambda: [session]
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    first = overlay.last_text()
    assert "0/2 reviewed" in first
    assert any("push patch differs" in line.partition("│")[2] for line in first.splitlines())
    assert "later.txt" not in first
    controller.handle_key(ecodes.KEY_RIGHT)
    if resume:
        controller.handle_key(ecodes.KEY_ESC)
        controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    second = overlay.last_text()
    controller.open_editor()
    controller.request_decline()
    assert not cursor and "Decline earlier.txt" not in overlay.last_text()
    assert "1/2 reviewed" in second and "earlier.txt [push]" in second
    assert expected in second and "+earlier change" not in second
    controller.handle_key(ecodes.KEY_ENTER)
    controller.handle_key(ecodes.KEY_P)
    assert tip not in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/review/")
    completed = Mock(return_value=True)
    controller._apply_confirmed_note = completed
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = push or queue" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert sum(call[0] == "show" for call in overlay.calls) == 1 + int(resume)
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    assert not controller.active
    controller.job_coordinator.enqueue.assert_called_once()
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == "task_complete"
    request["work"](Mock())
    assert completed.call_args.args[1:] == ("note-1", "acc-earlier")
    assert tip in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    print(None)
