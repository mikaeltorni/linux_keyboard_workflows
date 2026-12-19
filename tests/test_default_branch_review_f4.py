"""Tests for test_default_branch_review: f4 scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



@pytest.mark.parametrize("push_key", ["KEY_P"])
@pytest.mark.parametrize("blocked", [False, True])
def test_f4_offers_push_after_reviewing_the_only_delivery(deliveries, push_key, blocked):
    """Request the reviewed push from the final F4 screen without completing the task.

    Parameters: deliveries - isolated Git history; push_key - final action key;
        blocked - whether an earlier delivery still needs review.
    Returns: None.
    """
    print(f"deliveries={deliveries} push_key={push_key} blocked={blocked}")
    from unittest.mock import Mock

    from evdev import ecodes

    from tests.test_code_review_controller import _controller

    primary, remote, earlier, later, base, earlier_merge, later_merge = deliveries
    target, tip = (later, later_merge) if blocked else (earlier, earlier_merge)
    # Return the default branch to the first delivery in this isolated repository.
    if not blocked:
        _git(primary, "reset", "--hard", earlier_merge)
    controller, overlay, _state, _repository, _cursor, completed = _controller(target)
    controller.repository = GitReviewRepository()
    from src.code_review.models import ReviewSession

    selected = ReviewSession(
        "earlier", "note-1", str(target), "Managed", "codex", 1, "Earlier task",
        source_project_path=str(primary), tmux_name="acc-earlier",
    )
    controller.session_provider = lambda: [selected]
    controller.job_coordinator = Mock()
    from src.code_review.queued_review_hint import QueuedReviewHint
    controller.queued_review_hint = QueuedReviewHint(Mock())
    controller.focus_queued_review = Mock()
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    controller.handle_key(ecodes.KEY_P)
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    final_text = overlay.last_text()
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(getattr(ecodes, push_key))
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == "repo_push"
    assert "Enter = push or queue" in final_text
    assert "R = review earlier" not in final_text
    assert "C = move to Done" in final_text
    progress = Mock()
    request["work"](progress)
    assert _git(remote, "rev-parse", "refs/heads/master") == (base if blocked else tip)
    assert completed == []
    if blocked:
        assert progress.call_args.args[1].startswith("Queued")
        assert controller.handle_queued_review_hint(ecodes.KEY_F5)
        controller.focus_queued_review.assert_called_once()
        assert [file.path for file in controller.workspace.files] == ["earlier.txt"]
        controller.handle_key(ecodes.KEY_RIGHT)
        assert _git(remote, "rev-parse", "refs/heads/master") == tip
        assert completed == []
        controller.handle_key(ecodes.KEY_ESC)
    else:
        assert not controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert "C = move to Done" in overlay.last_text()
    assert controller.sessions[controller.session_index].tmux_name == "acc-earlier"
    controller.handle_key(ecodes.KEY_C)
    completion = controller.job_coordinator.enqueue.call_args.kwargs
    assert completion["kind"] == "task_complete"
    completion["work"](lambda *_: None)
    assert completed == ["note-1"]
    print(None)
