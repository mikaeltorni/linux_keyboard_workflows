"""Close the confirmed taskbar session against isolated Git remotes."""

from dataclasses import replace
from threading import Barrier, Lock
from unittest.mock import Mock

import pytest
from evdev import ecodes

from src.code_review.controller import VIBE_COMPLETE_OVERLAY_COLOR
from src.notes.default_branch_review import record_default_review
from src.notes.project_unpushed import build_session_review_candidates
from tests.test_acc_terminal_review import _git
from tests.test_default_branch_review_enter import _session
from tests.test_default_branch_review_support import deliveries
from tests.test_event_router_notes import _router
from tests.test_queued_session_review import completed_cli, private_state
from tests.test_session_completion_review import reopen_approved, session_review


def confirm_tile(tmp_path, review):
    """Deliver the authenticated close action for the exact tile through the router.
    Parameters: tmp_path - isolated runtime; review - real controller with test ports.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} review={object.__repr__(review)}")
    router, _ = _router(tmp_path)
    router._review = review
    review.overlay.calls.clear()
    router.open_acc_session_close("acc-selected")
    print(None)


@pytest.mark.parametrize("case", ["approved", "blocked", "dirty", "unreviewed", "empty"])
def test_confirmed_tile_closes_only_settled_work(tmp_path, deliveries, case):
    """Submit settled work once and retain the reviewer for outstanding changes.
    Parameters: tmp_path - isolated router; deliveries - local Git repositories; case - review state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} deliveries={deliveries} case={case}")
    primary, remote, earlier, later, base, tip, later_tip = deliveries
    target = later if case == "blocked" else earlier
    review, overlay, _ = _session(target, primary)
    review.apply_reviewed_note = Mock(return_value=True)
    if case == "empty":
        selected = replace(review.session_provider()[0], review_worktrees=())
        review.session_provider = lambda: [selected]
    elif case != "unreviewed":
        candidate, = build_session_review_candidates((target,))
        assert record_default_review(candidate)
        if case == "dirty":
            (target / "new.txt").write_text("new work")
    confirm_tile(tmp_path, review)
    if case in ("dirty", "unreviewed"):
        assert review.active and review.workspace.files
        review.job_coordinator.enqueue.assert_not_called()
        review.handle_key(ecodes.KEY_ESC)
        review.apply_reviewed_note.assert_not_called()
        assert _git(remote, "rev-parse", "master") == base
    else:
        assert not review.active
        assert ("color", VIBE_COMPLETE_OVERLAY_COLOR) not in overlay.calls
        review.job_coordinator.enqueue.assert_called_once()
        review.job_coordinator.enqueue.call_args.kwargs["work"](Mock())
        review.apply_reviewed_note.assert_called_once_with("complete", "note-1", "acc-selected")
        assert _git(remote, "rev-parse", "master") == (tip if case == "approved" else base)
        if case == "blocked":
            assert later_tip in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    print(None)


@pytest.mark.parametrize("outcome", ["ready", "cancel", "failed"])
def test_confirmed_tile_submits_whole_reviewed_session(tmp_path, session_review, outcome):
    """Request both approved worktrees before closing the original task once.
    Parameters: tmp_path - isolated router; session_review - local two-repository fixture; outcome - scan result.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} session_review=<isolated> outcome={outcome}")
    review, other, primary, linked, later = session_review
    reopen_approved(review, linked, later, queued=False)
    review.handle_key(ecodes.KEY_ESC)
    barrier = Barrier(2, timeout=5)
    load = review.repository.load_completion_workspace
    seen = set()
    read_lock = Lock()

    def scan(root, **kwargs):
        """Require concurrent first reads and simulate a failure or stale result.
        Parameters: root - checkout; kwargs - original loader options.
        Returns: the real Git workspace.
        """
        print(f"root={root} kwargs={kwargs}")
        with read_lock:
            first = root not in seen
            seen.add(root)
        if first:
            barrier.wait()
            if root == linked and outcome == "failed":
                raise OSError("unavailable checkout")
            if root == later and outcome == "cancel":
                review.close()
        result = load(root, **kwargs)
        print("result=<workspace>")
        return result

    review.repository.load_completion_workspace = scan
    confirm_tile(tmp_path, review)
    assert seen == {linked, later} and not barrier.broken
    if outcome != "ready":
        review.job_coordinator.enqueue.assert_not_called()
        review.apply_reviewed_note.assert_not_called()
        assert review.active == (outcome == "failed")
        print(None)
        return
    assert not review.active
    assert ("color", VIBE_COMPLETE_OVERLAY_COLOR) not in review.overlay.calls
    review.job_coordinator.enqueue.assert_called_once()
    review.job_coordinator.enqueue.call_args.kwargs["work"](Mock())
    review.apply_reviewed_note.assert_called_once()
    assert review.apply_reviewed_note.call_args.args[-1] == "acc-selected"
    assert _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    assert _git(other, "rev-parse", "origin/master") == _git(other, "rev-parse", "master")
    print(None)
