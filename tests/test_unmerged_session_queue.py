"""One set of pending commits for the queued review, terminal totals and F4."""

from dataclasses import replace
import subprocess

from evdev import ecodes
import pytest

from src.notes.review_prepare import prepare_session, session_stats
from tests.test_acc_terminal_review import _git
from tests.test_default_branch_review_support import deliveries  # noqa: F401
from tests.test_event_router_notes_support import _router
from tests.test_running_review_filter import _harness, _session_row, _write_snapshot
from tests.test_session_review_approvals import commit_file
from tests.test_skip_queued_reviews import _press, _press_skip_all


@pytest.fixture
def interrupted(deliveries, tmp_path, monkeypatch):
    """Publish an interrupted terminal with edits above a previously pushed merge.
    Parameters: deliveries - local origin fixture; tmp_path - isolated tracker root; monkeypatch - state isolation.
    Returns: the terminal row, tracker directory, notes controller and scan service.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path} monkeypatch={monkeypatch}")
    primary, _, earlier, later, *_ = deliveries
    _git(primary, "push", "origin", "master")
    commit_file(earlier, "new")
    state = tmp_path / "tracker"
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state))
    monkeypatch.setenv("KBW_NOTES_FILE", str(tmp_path / "absent"))
    row = _session_row("acc-interrupted", "note-1", "INTERRUPTED", review_worktrees=[str(earlier), str(later)])
    _write_snapshot(state, [row])
    notes, _, service = _harness(primary)
    review = notes.review_controller
    session = replace(review.session_provider()[0], tmux_name="acc-interrupted",
                      review_worktrees=tuple(row["review_worktrees"]))
    review.session_provider = lambda: [session]
    service.scan_reviews(False)
    print("result=<isolated interrupted session>")
    return row, state, notes, service


@pytest.mark.parametrize("skip", [False, True])
def test_review_before_merge_and_reopen_f4(interrupted, deliveries, tmp_path, skip):
    """Review only the pending suffix and reuse its approval while waiting for a merge.
    Parameters: interrupted - live queue fixture; deliveries - Git checkouts; tmp_path - router state; skip - use skip all.
    Returns: None.
    """
    print(f"interrupted=<fixture> deliveries={deliveries} tmp_path={tmp_path} skip={skip}")
    row, _, notes, service = interrupted
    primary, remote, earlier, _, _, _, published = deliveries
    review = notes.review_controller
    review.open_for_title("Demo", tmux_name="acc-interrupted")
    assert [item.path for item in review.workspace.files] == ["new.txt"]
    review.handle_key(ecodes.KEY_ESC)
    notes.open_queued_push_review()
    assert review.active and review.workspace.root == earlier
    assert "acc-interrupted" in review.overlay.last_text()
    assert [item.path for item in review.workspace.files] == ["new.txt"]
    if skip:
        router, _ = _router(tmp_path, notes=["a"])
        router._review = review
        _press_skip_all(router)
        assert "1 repository" in review.overlay.last_text() and "managed" in review.overlay.last_text()
        _press(router, ecodes.KEY_ENTER)
        assert not _git(primary, "for-each-ref", "refs/acc/push")
        _press(router, ecodes.KEY_ENTER)
    else:
        review.handle_key(ecodes.KEY_RIGHT)
        review.handle_key(ecodes.KEY_ENTER)
    assert not review.active
    assert _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push") == _git(earlier, "rev-parse", "HEAD")
    assert _git(remote, "rev-parse", "master") == published
    assert _git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/master"
    service.scan_reviews(False)
    notes.open_queued_push_review()
    assert not review.active
    assert session_stats(row["review_worktrees"], prepare_session(row, subprocess.run))["commits"] == 0
    review.open_for_title("Demo", tmux_name="acc-interrupted")
    assert review.pending_completion and "WORKTREES" not in review.overlay.last_text()
    review.handle_key(ecodes.KEY_ESC)
    (earlier / "dirty.txt").write_text("unsaved\n")
    review.open_for_title("Demo", tmux_name="acc-interrupted")
    assert [item.path for item in review.workspace.files] == ["dirty.txt"]
    print(None)


@pytest.mark.parametrize("change", ["running", "advanced", "removed", "reassigned", "ambiguous", "other-running"])
def test_changed_session_cannot_expand_clicked_review(interrupted, deliveries, change):
    """Reject stale checkout claims or new revisions between a click and its worker.
    Parameters: interrupted - scan fixture; deliveries - worktree history; change - concurrent update.
    Returns: None.
    """
    print(f"interrupted=<fixture> deliveries={deliveries} change={change}")
    row, state, notes, _ = interrupted
    primary, _, earlier, *_ = deliveries
    assert str(primary) in notes.job_coordinator.panel.review_push_jobs
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes.open_queued_push_review()
    if change == "advanced":
        _git(earlier, "commit", "--allow-empty", "-m", "newer")
    else:
        peer = dict(row, tmux_name="acc-peer")
        rows = {
            "running": [dict(row, phase="RUNNING")],
            "removed": [],
            "reassigned": [peer],
            "ambiguous": [row, peer],
            "other-running": [row, _session_row("acc-peer", "", "RUNNING", worktree_path=str(earlier))],
        }
        _write_snapshot(state, rows[change])
    workers.pop()()
    assert not notes.review_controller.active
    assert not _git(primary, "for-each-ref", "refs/acc/push")
    print(None)


def test_partial_approval_opens_only_remaining_work(interrupted, deliveries):
    """Continue one terminal across queue and F4 while its first request waits for a merge.
    Parameters: interrupted - isolated terminal; deliveries - local worktrees and origin.
    Returns: None.
    """
    print(f"interrupted=<fixture> deliveries={deliveries}")
    row, _, notes, service = interrupted
    primary, remote, earlier, later, _, _, published = deliveries
    commit_file(later, "next")
    service.scan_reviews(False)
    review = notes.review_controller
    notes.open_queued_push_review()
    assert review.workspace.root == earlier
    assert "WORKTREES 1/2" in review.overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert review.workspace.root == later
    review.handle_key(ecodes.KEY_ESC)
    service.scan_reviews(False)
    pending = session_stats(row["review_worktrees"], prepare_session(row, subprocess.run))
    assert pending["commits"] == 1 and pending["additions"] == 1
    review.open_for_title("Demo", tmux_name="acc-interrupted")
    assert review.workspace.root == later
    assert [item.path for item in review.workspace.files] == ["next.txt"]
    review.handle_key(ecodes.KEY_ESC)
    _git(primary, "merge", "--no-ff", "later")
    service.scan_reviews(False)
    notes.open_queued_push_review()
    assert review.workspace.root == later
    assert "new.txt" not in review.overlay.last_text()
    assert [item.path for item in review.workspace.files] == ["next.txt"]
    assert _git(remote, "rev-parse", "master") == published
    print(None)
