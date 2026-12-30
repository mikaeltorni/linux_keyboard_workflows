"""Reproduce the right-click queue against isolated Git remotes."""

import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from evdev import ecodes

from src.code_review.repository import GitReviewRepository
from src.hotkey.notes_mode_push import NotesPushMixin
from src.notes.default_branch_review import record_default_review
from src.notes.default_review_queue import request_review_push
from src.notes.job_panel import JobPanel
from src.notes.job_queue import JobQueue, STATUS_FAILED
from src.notes.project_unpushed import build_session_review_candidates
from src.notes.vibe_auto_push import VibeAutoPush
from tests.test_acc_terminal_review import _git
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review import deliveries


def scan(primary):
    """Run one background pass and connect the actual right-click handler.
    Parameters: primary - isolated main checkout.
    Returns: controller and jobs panel.
    """
    print(f"primary={primary}")
    panel = JobPanel(None, JobQueue())
    notes = NotesPushMixin()
    notes.review_controller = _controller(primary)[0]
    notes.review_controller.repository = GitReviewRepository()
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()
    service = VibeAutoPush(SimpleNamespace(path=primary / "absent"), notes.job_coordinator)
    service.stop_event.wait = lambda seconds: service.stop_event.set()
    service.run()
    print((notes, panel))
    return notes, panel


@pytest.mark.parametrize("approved", [False, True])
def test_discovery_requires_submission(deliveries, approved):
    """Recover missing requests without converting approvals into automatic pushes.
    Parameters: deliveries - managed repository fixture; approved - previously reviewed history.
    Returns: None.
    """
    print(f"deliveries={deliveries} approved={approved}")
    primary, remote, earlier, later, base, first, second = deliveries
    if approved:
        for path in (earlier, later):
            candidate, = build_session_review_candidates((path,))
            assert record_default_review(candidate)
    notes, panel = scan(primary)
    assert str(primary) in panel.review_push_jobs
    notes.open_queued_push_review()
    reviewer = notes.review_controller
    assert reviewer._push_candidate.delivery_head == (second if approved else first)
    assert reviewer.confirm_accept is approved
    reviewer.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == base
    assert not _git(primary, "for-each-ref", "refs/acc/push")
    notes.open_queued_push_review()
    for tip in ([second] if approved else [first, second]):
        assert reviewer._push_candidate.delivery_head == tip
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_P)
        assert _git(remote, "rev-parse", "master") == tip
    assert not panel.review_push_jobs
    print(None)


def test_waiting_worktree_conflict_and_stale_remote(deliveries):
    """Show both blockers while preserving staged edits and the pending worktree.
    Parameters: deliveries - isolated managed checkout with an independent branch.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, earlier, later, base, _, _ = deliveries
    _git(primary, "reset", "--hard", base)
    candidate, = build_session_review_candidates((earlier,))
    request_review_push(candidate, publish=False)
    (primary / "earlier.txt").write_text("local\n")
    _git(primary, "add", "earlier.txt")
    _git(primary, "commit", "-m", "competing change")
    (primary / "earlier.txt").write_text("staged\n")
    _git(primary, "add", "earlier.txt")
    _git(later, "push", str(remote), "HEAD:master")
    notes, panel = scan(primary)
    job = panel.review_push_jobs[str(primary)]
    assert job.status == STATUS_FAILED
    assert "diverged" in job.message.lower() and "conflict" in job.message.lower()
    notes.open_queued_push_review()
    notice = notes._notify_unpushed_push.call_args.args[0].lower()
    assert "conflict" in notice and "diverged" in notice
    assert _git(primary, "show", ":earlier.txt") == "staged"
    assert _git(primary, "for-each-ref", "refs/acc/push")
    print(None)


def test_click_refresh_and_dismissal(deliveries):
    """Refresh a changed remote before review and suppress only the dismissed divergence.
    Parameters: deliveries - managed repository fixture.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, earlier, later, base, first, second = deliveries
    notes, panel = scan(primary)
    _git(earlier, "commit", "--allow-empty", "-m", "remote update")
    _git(earlier, "push", str(remote), "HEAD:master")
    notes.open_queued_push_review()
    assert not notes.review_controller.active
    assert panel.review_push_jobs[str(primary)].status == STATUS_FAILED
    assert _git(primary, "rev-parse", "origin/master") == _git(remote, "rev-parse", "master")
    notes.clear_failed_jobs()
    assert not panel.sync_review_push(str(primary), discover=True)
    notes, panel = scan(primary)
    assert str(primary) not in panel.review_push_jobs
    _git(primary, "commit", "--allow-empty", "-m", "new delivery")
    assert panel.sync_review_push(str(primary), discover=True)
    print(None)


def test_discovery_limits_click_and_skips_published_history(deliveries):
    """Revalidate the clicked tips even when the local and remote heads both move.
    Parameters: deliveries - managed repository fixture.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, _, _, base, first, second = deliveries
    notes, panel = scan(primary)
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes.open_queued_push_review()
    _git(primary, "push", str(remote), f"{first}:master")
    _git(primary, "commit", "--allow-empty", "-m", "future")
    workers.pop()()
    reviewer = notes.review_controller
    assert reviewer._push_candidate.delivery_head == second
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_ENTER)
    workers.pop()()
    assert _git(remote, "rev-parse", "master") == second
    assert not reviewer.active
    assert panel.review_push_jobs[str(primary)].review_blockers == (_git(primary, "rev-parse", "HEAD"),)
    print(None)


def test_activity_roots_and_removed_projects(deliveries, monkeypatch, tmp_path):
    """Include activity roots once and retire unrequested rows outside the catalog.
    Parameters: deliveries - managed repository fixture; monkeypatch - tracker isolation; tmp_path - scratch root.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} tmp_path={tmp_path}")
    import json
    from src.notes import vibe_auto_push

    primary, remote, earlier, _, base, _, _ = deliveries
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(tmp_path))
    (tmp_path / "mt_stack" / "workstation.json").unlink()
    state = tmp_path / "daily_activity.json"
    state.write_text(json.dumps({"commit_roots": [str(primary), str(primary), str(earlier)]}))
    notes, panel = scan(primary)
    assert list(panel.review_push_jobs) == [str(primary)]
    service = VibeAutoPush(None, notes.job_coordinator)
    for hidden, vibe in [(True, False), (False, True)]:
        row = SimpleNamespace(path=str(primary), hidden=hidden, vibe=vibe)
        monkeypatch.setattr(vibe_auto_push, "read_projects_safe", lambda store: [row])
        service.scan_reviews(False)
        assert not panel.review_push_jobs
    state.write_text("{}")
    row = SimpleNamespace(path=str(primary), hidden=False, vibe=False)
    service.scan_reviews(False)
    assert list(panel.review_push_jobs) == [str(primary)]
    assert _git(remote, "rev-parse", "master") == base
    print(None)


def test_discovery_opt_out_keeps_explicit_requests(deliveries):
    """Exclude archived local history while retaining deliberate queue requests.
    Parameters: deliveries - managed repository fixture.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, earlier, later, base, first, second = deliveries
    _git(primary, "config", "--local", "phraseautomation.reviewDiscovery", "false")
    notes, panel = scan(primary)
    assert not panel.review_push_jobs
    candidate, = build_session_review_candidates((later,))
    request_review_push(candidate, publish=False)
    assert panel.sync_review_push(str(primary), discover=True)
    job = panel.review_push_jobs[str(primary)]
    assert job.review_requests == (second,) and job.review_blockers == (first,)
    assert _git(remote, "rev-parse", "master") == base
    print(None)


@pytest.mark.parametrize("change", ["none", "append", "destination"])
def test_terminal_reuses_only_verified_queue_approval(deliveries, monkeypatch, change):
    """Reopen F3 without the cursor cache, after approval and optional changes.
    Parameters: deliveries - two isolated integrations; monkeypatch - desktop substitute;
        change - no change, new task delivery, or distinct push destination.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch} change={change}")
    from src.hotkey import notes_mode_push

    primary, remote, earlier, later, base, first, second = deliveries
    candidate, = build_session_review_candidates((later,))
    request_review_push(candidate, publish=False)
    if change == "append":
        (later / "guide.txt").write_text("new instructions\n")
        _git(later, "add", "guide.txt")
        _git(later, "commit", "-m", "docs")
        _git(primary, "merge", "--no-ff", "later")
    if change == "destination":
        _git(primary, "remote", "set-url", "--push", "origin", str(primary.parent / "other"))
    notes, panel = scan(primary)
    monkeypatch.setattr(notes_mode_push, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-task", "review_worktrees": [str(later), str(earlier)]}],
    })
    monkeypatch.setattr(notes_mode_push, "snapshot_is_fresh", lambda _: True)
    notes.open_acc_session_review("acc-task")
    reviewer = notes.review_controller
    assert reviewer.active
    assert [file.path for file in reviewer.workspace.files] == [
        "guide.txt" if change == "append" else "later.txt"
    ]
    assert reviewer.confirm_accept is (change == "none")
    assert reviewer.reviewed_files == ({"later.txt"} if change == "none" else set())
    reviewer.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert reviewer.workspace.root == earlier
    remaining = 2 if change == "none" else 4
    assert f"Total left · {remaining} commits" in reviewer.overlay.last_text()
    reviewer.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == base
    print(None)


def test_confirm_only_patch_does_not_inflate_remaining_review(deliveries):
    """Keep confirmation available without counting approved commits as pending.
    Parameters: deliveries - isolated independent deliveries.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, earlier, later, base, first, second = deliveries
    candidate, = build_session_review_candidates((later,))
    assert record_default_review(candidate)
    notes, panel = scan(primary)
    notes.open_queued_push_review()
    reviewer = notes.review_controller
    assert reviewer._push_candidate.delivery_head == first
    assert "Total left · 2 commits" in reviewer.overlay.last_text()
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert reviewer._push_candidate.delivery_head == second and reviewer.confirm_accept
    reviewer.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == first
    print(None)


def test_restart_during_batch_publication(deliveries):
    """Keep both submissions across a restart while the network worker is paused.
    Parameters: deliveries - managed repository with two unpublished merges.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, _, _, base, first, second = deliveries
    notes, panel = scan(primary)
    notes.open_queued_push_review()
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    reviewer = notes.review_controller
    for tip in (first, second):
        assert reviewer._push_candidate.delivery_head == tip
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_P)
    assert not reviewer.active and len(workers) == 1
    assert _git(remote, "rev-parse", "master") == base
    for prefix in ("refs/acc/review", "refs/acc/push"):
        assert set(_git(primary, "for-each-ref", "--format=%(objectname)", prefix).split()) == {first, second}
    # A new service has no access to the first process's pending callbacks.
    _, restored = scan(primary)
    assert _git(remote, "rev-parse", "master") == second
    assert str(primary) not in restored.review_push_jobs
    print(None)


def test_batch_save_failure_stays_on_current_patch(deliveries):
    """Defer Git off input handling and retry a failed local save before moving on.
    Parameters: deliveries - managed repository with two unpublished merges.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, _, _, base, first, second = deliveries
    notes, panel = scan(primary)
    notes.open_queued_push_review()
    reviewer = notes.review_controller
    reviewer.handle_key(ecodes.KEY_RIGHT)
    work = []
    reviewer.submit = work.append
    reviewer.handle_key(ecodes.KEY_P)
    assert reviewer.accepting and not _git(primary, "for-each-ref", "refs/acc/push")
    _git(primary, "remote", "set-url", "--push", "origin", str(primary.parent / "other"))
    while work:
        work.pop(0)()
    assert "Could not save submission" in reviewer.overlay.last_text()
    assert reviewer.active and reviewer._push_candidate.delivery_head == first
    assert not _git(primary, "for-each-ref", "refs/acc/push", "refs/acc/review")
    _git(primary, "remote", "set-url", "--push", "origin", str(remote))
    reviewer.submit = lambda run: run()
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert reviewer._push_candidate.delivery_head == second
    assert _git(remote, "rev-parse", "master") == first
    print(None)


def test_non_diverged_worktree_conflict_fails_and_clears_without_dismissal(deliveries):
    """Fail a standalone worktree conflict and clear only the conflicting ref without dismissing divergence.

    Parameters: deliveries - isolated managed checkout with two independent worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.job_queue import STATUS_QUEUED

    primary, remote, earlier, later, base, _, _ = deliveries
    _git(primary, "reset", "--hard", base)
    earlier_cand, later_cand = build_session_review_candidates((earlier, later))
    request_review_push(earlier_cand, publish=False)
    request_review_push(later_cand, publish=False)

    (primary / "earlier.txt").write_text("published local\n")
    _git(primary, "add", "earlier.txt")
    _git(primary, "commit", "-m", "competing published edit")
    master_cand, = build_session_review_candidates((primary,))
    assert record_default_review(master_cand)
    _git(primary, "push", str(remote), "HEAD:master")
    reviews_before = _git(primary, "for-each-ref", "refs/acc/review/")
    assert reviews_before != ""

    notes, panel = scan(primary)
    job = panel.review_push_jobs[str(primary)]
    assert job.status == STATUS_FAILED
    assert "conflict" in job.message.lower()
    assert str(primary) in panel.failed_review_paths()

    notes.clear_failed_jobs()
    assert "Cleared 1 failed job(s)." == notes._notify_unpushed_push.call_args.args[0]
    remaining_refs = _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/").split()
    assert earlier_cand.review_head not in remaining_refs
    assert later_cand.review_head in remaining_refs
    assert _git(primary, "for-each-ref", "refs/acc/review/") == reviews_before
    assert "phraseautomation.dismisseddivergence=" not in _git(primary, "config", "--local", "--list").lower()
    updated = panel.review_push_jobs[str(primary)]
    assert updated.status == STATUS_QUEUED
    assert updated.message == "Waiting for worktree merge"
    print(None)


def test_non_diverged_worktree_conflict_with_blocker_stays_queued(deliveries):
    """Keep a conflicting worktree row queued when unreviewed blockers remain while allowing conflict clearing.

    Parameters: deliveries - isolated managed checkout with an independent worktree.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.job_queue import STATUS_QUEUED

    primary, _remote, earlier, _later, base, _, _ = deliveries
    _git(primary, "reset", "--hard", base)
    earlier_cand, = build_session_review_candidates((earlier,))
    request_review_push(earlier_cand, publish=False)
    (primary / "earlier.txt").write_text("unreviewed edit\n")
    _git(primary, "add", "earlier.txt")
    _git(primary, "commit", "-m", "unreviewed competing edit")

    notes, panel = scan(primary)
    job = panel.review_push_jobs[str(primary)]
    assert job.status == STATUS_QUEUED
    assert "conflict" in job.message.lower()
    assert str(primary) in panel.failed_review_paths()
    notes.open_queued_push_review()
    assert notes.review_controller.active
    assert "conflict" in notes._notify_unpushed_push.call_args.args[0].lower()
    notes.review_controller.handle_key(ecodes.KEY_ESC)
    print(None)
