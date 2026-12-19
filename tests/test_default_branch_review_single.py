"""Tests for test_default_branch_review: single scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



@pytest.mark.parametrize("revisions", [0, 1, 2])
def test_single_worktree_can_review_consecutive_deliveries_together(deliveries, revisions):
    """Offer one push even when earlier deliveries edited the same file.

    Parameters: deliveries - isolated origin, default branch and worktrees; revisions - repeated edits before docs.
    Returns: None.
    """
    print(f"deliveries={deliveries} revisions={revisions}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    _git(primary, "reset", "--hard", earlier_merge)
    for revision in range(revisions):
        (earlier / "earlier.txt").write_text(f"revision {revision}\n")
        _git(earlier, "commit", "-am", "revise implementation")
        _git(primary, "merge", "--no-ff", "earlier")
    (earlier / "guide.txt").write_text("guide\n")
    _git(earlier, "add", "guide.txt")
    _git(earlier, "commit", "-m", "docs: add guide")
    _git(primary, "merge", "--no-ff", "earlier")
    tip = _git(primary, "rev-parse", "HEAD")
    candidate, = build_session_review_candidates((earlier,))
    assert candidate.review_base == base
    assert candidate.delivery_head == tip
    controller, overlay, _state, _repository, _cursor, _completed = _controller(earlier)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("earlier", "note-1", str(earlier), "Managed", "codex", 1, "Earlier task",
                      source_project_path=str(primary), tmux_name="acc-earlier")
    ]
    controller.job_coordinator = Mock()
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    assert [file.path for file in controller.workspace.files] == ["earlier.txt", "guide.txt"]
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = push or queue" in overlay.last_text()
    controller._apply_confirmed_note = Mock(return_value=True)
    controller.handle_key(ecodes.KEY_ENTER if revisions else ecodes.KEY_P)
    controller.job_coordinator.enqueue.assert_called_once()
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == ("task_complete" if revisions else "repo_push")
    assert controller.active is (not revisions)
    request["work"](Mock())
    assert _git(remote, "rev-parse", "refs/heads/master") == tip
    print(None)
