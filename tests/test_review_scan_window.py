"""Require click reviews to show a window before any Git scan runs."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from evdev import ecodes

from src.hotkey import notes_mode_push as module
from src.hotkey.notes_mode_push import NotesPushMixin
from src.notes.job_panel import JobPanel
from src.notes.job_queue import KIND_REPO_PUSH, BackgroundJob, JobQueue
from src.notes.project_unpushed import UnpushedPushCandidate
from tests.test_code_review_controller import _controller


def click_review(tmp_path, monkeypatch, source, *, found=True):
    """Connect one click source to a real reviewer with a deferred worker.

    Parameters: tmp_path - review checkout; monkeypatch - Git substitutes;
        source - queue or terminal click; found - whether the scan finds a patch.
    Returns: the click action, reviewer, pending workers, scan mock and Notes controller.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} source={source} found={found}")
    candidate = UnpushedPushCandidate(
        identity="task", commits=(), visibility="unknown", repo_path="/task",
        delivery_repo="/task", project_name="Task", branch_name="main", count=1,
        delivery_head="head",
    )
    scan = Mock(return_value=(candidate,) if found else ())
    monkeypatch.setattr(module, "queued_review_candidates", scan)
    monkeypatch.setattr(module, "build_session_review_candidates", scan)
    monkeypatch.setattr(module, "snapshot_is_fresh", lambda _: True)
    monkeypatch.setattr(module, "read_published_snapshot", lambda: {"entries": [
        {"tmux_name": "acc-task", "review_worktrees": ["/task"]},
    ]})
    panel = JobPanel(None, JobQueue())
    panel.sync_review_push = Mock()
    panel.sync_review_batch = Mock()
    panel.review_push_jobs["/task"] = BackgroundJob("task", KIND_REPO_PUSH, "Task")
    reviewer = _controller(tmp_path)[0]
    reviewer.repository.load_unpushed_workspace = Mock(return_value=reviewer.repository.workspace)
    notes, workers = NotesPushMixin(), []
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    notes._unpushed_push_thread_runner = workers.append
    notes._unpushed_push_runner = Mock(return_value=SimpleNamespace(returncode=1, stdout=""))
    notes._notify_unpushed_push = Mock()
    notes._acc_candidate_is_vibe = lambda _: False
    action = (notes.open_queued_push_review if source == "queue"
              else lambda: notes.open_acc_session_review("acc-task"))
    result = action, reviewer, workers, scan, notes
    print(f"source={source} workers={len(workers)}")
    return result


@pytest.mark.parametrize("source", ["queue", "terminal"])
def test_click_shows_window_before_scan(tmp_path, monkeypatch, source):
    """Show one loading window at the click and reuse it for the patch.

    Parameters: tmp_path - review checkout; monkeypatch - Git substitutes; source - click source.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} source={source}")
    action, reviewer, workers, scan, _ = click_review(tmp_path, monkeypatch, source)
    action()
    scan.assert_not_called()
    assert reviewer.active and reviewer.preparing_open
    assert "Esc = cancel" in reviewer.overlay.last_text()
    action()
    assert len(workers) == 1
    workers.pop()()
    assert reviewer.active and not reviewer.preparing_open
    assert reviewer._push_candidate.project_name == "Task"
    assert "Esc = cancel" not in reviewer.overlay.last_text()
    assert reviewer.overlay.calls.count(("show", "", True)) == 1
    assert ("hide",) not in reviewer.overlay.calls
    print(None)


@pytest.mark.parametrize("source", ["queue", "terminal"])
def test_cancelled_scan_never_opens_and_allows_new_click(tmp_path, monkeypatch, source):
    """Drop a cancelled scan's result while a later click opens normally.

    Parameters: tmp_path - review checkout; monkeypatch - Git substitutes; source - click source.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} source={source}")
    action, reviewer, workers, _, _ = click_review(tmp_path, monkeypatch, source)
    action()
    reviewer.handle_key(ecodes.KEY_ESC)
    assert not reviewer.active and ("hide",) in reviewer.overlay.calls[-2:]
    action()
    assert len(workers) == 2
    workers.pop(0)()
    assert reviewer.preparing_open and reviewer._push_candidate is None
    workers.pop(0)()
    assert reviewer.active and reviewer._push_candidate.project_name == "Task"
    print(None)


@pytest.mark.parametrize("failure", [False, True])
def test_scan_without_patch_closes_window(tmp_path, monkeypatch, failure):
    """Close the loading window when a queue scan is empty or fails.

    Parameters: tmp_path - review checkout; monkeypatch - Git substitutes; failure - raise in the scan.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} failure={failure}")
    action, reviewer, workers, scan, notes = click_review(tmp_path, monkeypatch, "queue", found=False)
    scan.side_effect = OSError("git unavailable") if failure else None
    action()
    if failure:
        with pytest.raises(OSError):
            workers.pop()()
    else:
        workers.pop()()
        notes._notify_unpushed_push.assert_called_once()
    assert not reviewer.active and not reviewer.preparing_open
    assert ("hide",) in reviewer.overlay.calls[-2:]
    print(None)
