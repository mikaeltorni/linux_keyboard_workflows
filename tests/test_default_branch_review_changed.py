"""Tests for test_default_branch_review: changed scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def test_changed_merge_offers_committed_review_before_push(deliveries):
    """Offer the exact committed patch when the aggregate cannot authorize it.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    _git(primary, "reset", "--hard", earlier_merge)
    (earlier / "earlier.txt").write_text("revised\n")
    _git(earlier, "commit", "-am", "revise earlier")
    _git(primary, "merge", "--no-ff", "--no-commit", "earlier")
    (primary / "earlier.txt").write_text("different integration result\n")
    _git(primary, "commit", "-am", "resolve during integration")
    tip = _git(primary, "rev-parse", "HEAD")
    controller, overlay, _state, _repository, _cursor, _completed = _controller(earlier)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("earlier", "note-1", str(earlier), "Managed", "codex", 1, "Earlier task",
                      source_project_path=str(primary), tmux_name="acc-earlier")
    ]
    controller.job_coordinator = Mock()
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = review push" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller._push_candidate.delivery_head == tip
    controller.handle_key(ecodes.KEY_P)
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    controller.job_coordinator.enqueue.assert_not_called()
    completed = Mock(return_value=True)
    controller._apply_confirmed_note = completed
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "queue and close" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert not controller.active
    controller.job_coordinator.enqueue.assert_called_once()
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == "task_complete"
    request["work"](Mock())
    assert completed.call_args.args[1:] == ("note-1", "acc-earlier")
    print(None)
