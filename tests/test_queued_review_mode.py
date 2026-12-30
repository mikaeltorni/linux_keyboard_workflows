"""Exercise the taskbar's batch review from queue selection through approval."""

import socket
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from evdev import ecodes

from src.hotkey.notes_mode_push import NotesPushMixin
from src.interceptor import _open_terminal_review_socket, _read_terminal_review_request
from src.notes.job_panel import JobPanel
from src.notes.job_queue import BackgroundJob, JobQueue, KIND_REPO_PUSH
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review import deliveries


def test_review_queue_socket_request(tmp_path):
    """Distinguish a batch review request from a single terminal identity.

    Parameters: tmp_path - isolated runtime directory used to name the abstract socket.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    with _open_terminal_review_socket(str(tmp_path)) as listener:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.sendto(b"review-queue", listener.getsockname())
        assert _read_terminal_review_request(listener) == ("review-queue", "")
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.sendto(b"review-decline", listener.getsockname())
        assert _read_terminal_review_request(listener) == ("review-decline", "")
    print(None)


@pytest.mark.parametrize("finish, sync_error", [(False, False), (True, False), (True, True)])
def test_batch_reviews_bottom_row_first_and_leaves_sessions_open(tmp_path, monkeypatch, finish, sync_error):
    """Require approval for each opened diff and keep its session on cancellation or push.

    Parameters: tmp_path - isolated review checkout; monkeypatch - substitute Git and session effects;
        finish - submit the second patch instead of cancelling; sync_error - fail the first panel update.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} finish={finish} sync_error={sync_error}")
    from src.hotkey import notes_mode_push as module

    from src.notes.project_unpushed import UnpushedPushCandidate

    upper = UnpushedPushCandidate(identity="top", commits=(), visibility="unknown", repo_path="/top", delivery_repo="/top", project_name="Top",
                            branch_name="main", count=1, delivery_head="upper")
    lower = UnpushedPushCandidate(identity="bottom", commits=(), visibility="unknown", repo_path="/bottom", delivery_repo="/bottom", project_name="Bottom",
                            branch_name="main", count=1, delivery_head="lower")
    candidates = Mock(side_effect=lambda path, **kwargs: {"/top": (upper,), "/bottom": (lower,)}[path])
    monkeypatch.setattr(module, "queued_review_candidates", candidates, raising=False)

    panel = JobPanel(None, JobQueue())
    panel.sync_review_push = Mock()
    if sync_error:
        panel.sync_review_push.side_effect = [OSError("panel unavailable"), None]
    panel.review_push_jobs.update({
        "/top": BackgroundJob("top", KIND_REPO_PUSH, "Top"),
        "/bottom": BackgroundJob("bottom", KIND_REPO_PUSH, "Bottom"),
    })
    notes = NotesPushMixin()
    reviewer, _, _, _, _, completed = _controller(tmp_path)
    reviewer.repository.load_unpushed_workspace = Mock(return_value=reviewer.repository.workspace)
    reviewer.focus_queued_review = Mock()
    reviewer.close_session = Mock()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes._unpushed_push_runner = Mock()
    notes._notify_unpushed_push = Mock()
    save, publish = Mock(), Mock()
    monkeypatch.setattr(module, "request_review_push", save)
    monkeypatch.setattr(module, "advance_saved_submission", publish)

    notes.open_queued_push_review()
    candidates.assert_not_called()
    workers.pop()()
    assert reviewer._push_candidate is lower
    assert ("show", "", True) in reviewer.overlay.calls
    assert "Queued review 1/2" in reviewer.overlay.last_text()
    assert reviewer._push_closes_task is False
    publish.assert_not_called()
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_ENTER)
    # Hold the publication worker until the user finishes the second review.
    assert reviewer.active and reviewer._push_candidate is upper
    assert ("hide",) not in reviewer.overlay.calls
    assert reviewer.overlay.calls.count(("show", "", True)) == 1
    assert "Queued review 2/2" in reviewer.overlay.last_text()
    assert reviewer._push_closes_task is False
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert reviewer.active and not reviewer.reviewed_files  # new patch needs its own review
    if finish:
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_P)
    else:
        reviewer.handle_key(ecodes.KEY_ESC)
    assert not reviewer.active
    publish.assert_not_called()
    notes.open_queued_push_review()
    assert len(workers) == 1
    workers.pop()()
    approved = [lower, upper] if finish else [lower]
    assert save.call_args_list == [call(item, publish=False, runner=notes._unpushed_push_runner) for item in approved]
    assert publish.call_args_list == [call(item, runner=notes._unpushed_push_runner) for item in approved]
    assert panel.sync_review_push.call_args_list == [call(item.delivery_repo) for item in approved]
    if sync_error:
        assert "panel unavailable" in notes._notify_unpushed_push.call_args_list[1].args[0]
    assert notes._notify_unpushed_push.call_args_list.count(call(publish.return_value)) == len(approved)
    assert not workers
    reviewer.close_session.assert_not_called()
    assert not completed
    print(None)




def test_new_push_in_same_repository_waits_for_next_click(deliveries):
    """Bound the batch and publication even when another request arrives before scanning.

    Parameters: deliveries - local origin and two integrated changes.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    import subprocess
    from src.code_review.repository import GitReviewRepository
    from src.notes.default_review_queue import request_review_push
    from src.notes.project_unpushed import build_session_review_candidates
    from tests.test_acc_terminal_review import _git

    primary, remote, earlier, later, base, first, second = deliveries
    target, = build_session_review_candidates((later,))
    request_review_push(target, publish=False)
    panel = JobPanel(None, JobQueue())
    panel.sync_review_push(str(primary))
    notes = NotesPushMixin()
    reviewer, overlay, _, _, _, completed = _controller(primary)
    reviewer.repository = GitReviewRepository()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()
    notes.open_queued_push_review()
    for name in ("third", "fourth", "fifth", "sixth"):
        (primary / name).write_text(name)
        _git(primary, "add", name)
        _git(primary, "commit", "-m", name)
        added, = build_session_review_candidates((primary,))
        if name == "fifth":
            deferred = added.delivery_head
        else:
            request_review_push(added, publish=False)
    panel.sync_review_push(str(primary))
    workers.pop()()
    assert reviewer._push_candidate.delivery_head == first
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert not workers
    reviewer.handle_key(ecodes.KEY_RIGHT)
    assert _git(remote, "rev-parse", "master") == base
    assert "P / Enter = push and continue" in overlay.last_text()
    reviewer.handle_key(ecodes.KEY_P)
    workers.pop()()
    assert _git(remote, "rev-parse", "master") == second
    assert not reviewer.active and not completed
    assert str(primary) in panel.review_push_jobs
    notes.open_queued_push_review()
    workers.pop()()
    assert reviewer._push_candidate.delivery_head == deferred
    reviewer.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == second
    print(None)


def test_right_click_without_blockers_advances_and_reports_diverged_repos(deliveries, tmp_path):
    """Right-clicking a queue with no reviewable blockers refreshes and reports diverged repos.

    Parameters: deliveries - local origin and integrated worktrees; tmp_path - scratch dir for remote divergence.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path}")
    import subprocess
    from src.code_review.repository import GitReviewRepository
    from src.notes.default_review_queue import request_review_push
    from src.notes.job_queue import STATUS_FAILED
    from src.notes.project_unpushed import build_session_review_candidates
    from tests.test_acc_terminal_review import _git

    primary, remote, earlier, _later, _base, _first, _second = deliveries
    target, = build_session_review_candidates((earlier,))
    request_review_push(target, publish=False)

    side = tmp_path / "remote-side"
    _git(tmp_path, "clone", str(remote), str(side))
    _git(side, "config", "user.name", "Test")
    _git(side, "config", "user.email", "test@example.com")
    (side / ".gitignore").write_text("tmp/\n")
    _git(side, "add", ".gitignore")
    _git(side, "commit", "-m", "chore: ignore root tmp directory")
    _git(side, "push", "origin", "HEAD:refs/heads/master")

    panel = JobPanel(None, JobQueue())
    panel.sync_review_push(str(primary))
    notes = NotesPushMixin()
    reviewer, _overlay, _, _, _, _completed = _controller(primary)
    reviewer.repository = GitReviewRepository()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()

    notes.open_queued_push_review()
    workers.pop()()
    assert panel.review_push_jobs[str(primary)].status == STATUS_FAILED
    notes._notify_unpushed_push.assert_called_once()
    notice = notes._notify_unpushed_push.call_args.args[0]
    assert "diverged" in notice.lower()
    assert primary.name in notice
    print(None)


def test_queued_review_opens_earliest_first_and_pushes_gradually(deliveries):
    """Open the oldest unreviewed blocker first and publish each approved prefix in turn.

    Parameters: deliveries - local origin and two integrated worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    import subprocess
    from src.code_review.repository import GitReviewRepository
    from src.notes.default_review_queue import request_review_push
    from src.notes.project_unpushed import build_session_review_candidates
    from tests.test_acc_terminal_review import _git

    primary, remote, _earlier, _later, base, first, second = deliveries
    (primary / "third.txt").write_text("third\n")
    _git(primary, "add", "third.txt")
    _git(primary, "commit", "-m", "third")
    third_cand, = build_session_review_candidates((primary,))
    third = third_cand.delivery_head
    request_review_push(third_cand, publish=False)

    panel = JobPanel(None, JobQueue())
    panel.sync_review_push(str(primary))
    notes = NotesPushMixin()
    reviewer, _overlay, _, _, _, _completed = _controller(primary)
    reviewer.repository = GitReviewRepository()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()

    notes.open_queued_push_review()
    workers.pop()()
    assert reviewer._push_candidate.delivery_head == first
    assert _git(remote, "rev-parse", "master") == base

    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_P)
    assert reviewer.active and reviewer._push_candidate.delivery_head == second
    workers.pop()()
    assert _git(remote, "rev-parse", "master") == first

    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_P)
    assert not reviewer.active
    workers.pop()()
    assert _git(remote, "rev-parse", "master") == third
    assert str(primary) not in panel.review_push_jobs
    print(None)


def test_clear_failed_jobs_socket_request(tmp_path):
    """Parse clear-failed-jobs datagrams on the existing terminal review socket.

    Parameters: tmp_path - isolated runtime directory used to name the abstract socket.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    with _open_terminal_review_socket(str(tmp_path)) as listener:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.sendto(b"clear-failed-jobs", listener.getsockname())
        assert _read_terminal_review_request(listener) == ("clear-failed-jobs", "")
    print(None)


def test_clear_failed_jobs_clears_diverged_and_queue_failures_preserving_queued(deliveries, tmp_path):
    """Clear diverged push refs and failed queue rows while keeping queued jobs intact across rescans.

    Parameters: deliveries - local origin and integrated worktrees; tmp_path - scratch dir.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path}")
    import subprocess
    from src.notes.default_review_queue import advance_review_push_queue, request_review_push
    from src.notes.job_queue import STATUS_FAILED, STATUS_QUEUED
    from src.notes.project_unpushed import build_session_review_candidates
    from tests.test_acc_terminal_review import _git

    primary, remote, earlier, _later, _base, _first, _second = deliveries
    target, = build_session_review_candidates((earlier,))
    request_review_push(target, publish=False)

    side = tmp_path / "remote-side"
    _git(tmp_path, "clone", str(remote), str(side))
    _git(side, "config", "user.name", "Test")
    _git(side, "config", "user.email", "test@example.com")
    (side / ".gitignore").write_text("tmp/\n")
    _git(side, "add", ".gitignore")
    _git(side, "commit", "-m", "chore: ignore root tmp directory")
    _git(side, "push", "origin", "HEAD:refs/heads/master")
    assert advance_review_push_queue(str(primary)) == ""

    queue = JobQueue()
    transient = queue.enqueue(kind=KIND_REPO_PUSH, label="TransientFail")
    queue.mark_running(transient.id)
    queue.finish(transient.id, success=False, message="Offline")

    panel = JobPanel(None, queue)
    panel.sync_review_push(str(primary))
    assert panel.review_push_jobs[str(primary)].status == STATUS_FAILED
    panel.review_push_jobs["/queued-repo"] = BackgroundJob(
        id="review-push:/queued-repo", kind=KIND_REPO_PUSH, label="queued-repo",
        status=STATUS_QUEUED, message="Waiting for worktree merge",
    )

    notes = NotesPushMixin()
    notes.job_coordinator = SimpleNamespace(panel=panel)
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()

    notes.clear_failed_jobs()
    assert len(workers) == 1
    workers.pop()()

    assert str(primary) not in panel.review_push_jobs
    assert "/queued-repo" in panel.review_push_jobs
    assert queue.snapshot() == ()
    assert not panel.sync_review_push(str(primary))
    notes._notify_unpushed_push.assert_called_once_with("Cleared 2 failed job(s).")
    print(None)


def test_close_after_batch_review_only_shows_new_changes(deliveries):
    """Reuse the feature and docs approvals even while the push is waiting.

    Parameters: deliveries - local origin and two integrated worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    import subprocess
    from src.code_review.models import ReviewSession
    from src.code_review.repository import GitReviewRepository
    from src.notes import default_review_queue as queue
    from src.notes.project_unpushed import build_session_review_candidates
    from tests.test_acc_terminal_review import _git

    primary, remote, _earlier, later, base, first, second = deliveries
    (later / "guide.txt").write_text("guide\n")
    _git(later, "add", "guide.txt")
    _git(later, "commit", "-m", "docs")
    _git(primary, "merge", "--no-ff", "later")
    docs = _git(primary, "rev-parse", "HEAD")
    _git(primary, "commit", "--allow-empty", "-m", "later delivery")
    target, = build_session_review_candidates((primary,))
    queue.request_review_push(target, publish=False)
    refuse = remote / "hooks" / "pre-receive"
    refuse.parent.mkdir(exist_ok=True)
    refuse.write_text("#!/bin/sh\nexit 1\n")
    refuse.chmod(0o755)
    panel = JobPanel(None, JobQueue())
    panel.sync_review_push(str(primary))
    notes = NotesPushMixin()
    reviewer, _, _, _, _, _ = _controller(primary)
    reviewer.repository = GitReviewRepository()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()
    notes.open_queued_push_review()
    for tip in (first, second, docs):
        assert reviewer._push_candidate.delivery_head == tip
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_ENTER)
    assert not reviewer.active
    assert _git(remote, "rev-parse", "master") == base

    close, overlay, _, _, _, completed = _controller(later)
    close.repository = GitReviewRepository()
    close.session_provider = lambda: [
        ReviewSession("later", "note-1", str(later), "Managed", "antigravity", 1, "Later task",
                      tmux_name="acc-later", review_worktrees=(str(later),))
    ]
    close.open_for_title("Later task", tmux_name="acc-later")
    assert close.pending_completion is not None, overlay.last_text()
    assert "move to Done" in overlay.last_text()
    close.handle_key(ecodes.KEY_ESC)
    assert not completed

    # The first merge can reach the remote while its docs push is waiting.
    refuse.unlink()
    _git(primary, "push", "origin", f"{second}:master")
    close.open_for_title("Later task", tmux_name="acc-later")
    assert close.pending_completion is not None, overlay.last_text()
    close.handle_key(ecodes.KEY_ESC)

    # A mode-only edit was present at close in the original screenshot session.
    (later / "guide.txt").chmod(0o755)
    close.open_for_title("Later task", tmux_name="acc-later")
    assert close.pending_completion is None
    assert [item.path for item in close.workspace.files] == ["guide.txt"]
    close.handle_key(ecodes.KEY_ESC)
    _git(later, "commit", "-am", "change mode")
    (later / "new.txt").write_text("untracked\n")
    close.open_for_note("note-1")
    assert [item.path for item in close.workspace.files] == ["guide.txt", "new.txt"]
    assert not completed
    assert _git(remote, "rev-parse", "master") == second
    print(None)


def test_close_reuses_only_verified_reviews_across_worktrees(deliveries):
    """Continue to an unreviewed checkout and keep published history accessible.

    Parameters: deliveries - local origin and two integrated worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.code_review.models import ReviewSession
    from src.code_review.repository import GitReviewRepository
    from src.notes.default_review_queue import request_review_push, advance_review_push_queue
    from src.notes.project_unpushed import build_session_review_candidates
    from tests.test_acc_terminal_review import _git

    primary, remote, earlier, later, base, _first, second = deliveries
    earlier_patch, later_patch = build_session_review_candidates((earlier, later))
    request_review_push(earlier_patch, publish=False)
    close, overlay, _, _, _, completed = _controller(earlier)
    close.repository = GitReviewRepository()
    close.session_provider = lambda: [
        ReviewSession("one", "note-1", str(primary), "Managed", "codex", 1, "Task",
                      tmux_name="acc-task", review_worktrees=(str(earlier), str(later)))
    ]
    close.open_for_title("Task", tmux_name="acc-task")
    assert close.pending_completion is None
    assert close.workspace.root == later
    from tests.test_acc_terminal_review import _group_cells
    earlier_cells = _group_cells(overlay, earlier.name)
    assert len(earlier_cells) == 2 and "earlier.txt" in earlier_cells[1]
    assert all("✓" in cell for cell in earlier_cells)
    assert not any("✓" in cell for cell in _group_cells(overlay, later.name))
    assert [item.path for item in close.workspace.files] == ["later.txt"]
    close.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == base
    request_review_push(later_patch, publish=False)
    assert advance_review_push_queue(str(primary)) == second
    close.open_for_title("Task", tmux_name="acc-task")
    assert close.pending_completion is not None, overlay.last_text()
    assert "Already published on origin/master" in overlay.last_text()
    close.handle_key(ecodes.KEY_H)
    assert "Published task diff (read-only)" in overlay.last_text()
    close.handle_key(ecodes.KEY_ENTER)
    assert not completed
    close.handle_key(ecodes.KEY_ESC)
    close.handle_key(ecodes.KEY_ENTER)
    assert completed == ["note-1"]
    print(None)


def test_close_requires_exact_approved_patch_and_destination(deliveries):
    """Reject approvals for an edited merge or changed remote and preserve staged edits.

    Parameters: deliveries - isolated origin and two integrated worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.code_review.repository import GitReviewRepository
    from src.notes.default_review_queue import request_review_push
    from src.notes.project_unpushed import build_session_review_candidates
    from tests.test_acc_terminal_review import _git

    primary, remote, earlier, later, *_ = deliveries
    repository = GitReviewRepository()
    approved, = build_session_review_candidates((earlier,))
    request_review_push(approved, publish=False)
    assert not repository.load_completion_workspace(earlier).files
    _git(primary, "remote", "set-url", "--push", "origin", str(remote.parent / "other"))
    assert [item.path for item in repository.load_completion_workspace(earlier).files] == ["earlier.txt"]
    _git(primary, "remote", "set-url", "--push", "origin", str(remote))
    (earlier / "earlier.txt").write_text("staged change\n")
    _git(earlier, "add", "earlier.txt")
    staged = repository.load_completion_workspace(earlier)
    assert [item.path for item in staged.files] == ["earlier.txt"]
    assert any(line.text == "staged change" for line in staged.files[0].lines)
    assert _git(earlier, "diff", "--cached", "--name-only") == "earlier.txt"

    (later / "another.txt").write_text("branch version\n")
    _git(later, "add", "another.txt")
    _git(later, "commit", "-m", "follow-up")
    _git(primary, "merge", "--no-ff", "--no-commit", "later")
    (primary / "another.txt").write_text("different resolution\n")
    _git(primary, "commit", "-am", "merge with edits")
    merged, = build_session_review_candidates((later,))
    request_review_push(merged, publish=False)
    assert [item.path for item in repository.load_completion_workspace(later).files] == ["another.txt"]
    print(None)


def test_mixed_batch_identifies_skipped_diverged_repository(deliveries):
    """Explain a failed repository's absence while another queued patch opens.

    Parameters: deliveries - local origin and two integrated worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    import subprocess
    from src.code_review.repository import GitReviewRepository
    from src.notes.default_review_queue import request_review_push
    from src.notes.job_queue import STATUS_FAILED
    from src.notes.project_unpushed import build_session_review_candidates

    primary, _, earlier, later, *_ = deliveries
    target, = build_session_review_candidates((later,))
    request_review_push(target, publish=False)
    panel = JobPanel(None, JobQueue())
    panel.sync_review_push(str(primary))
    panel.review_push_jobs[str(primary.parent / "other")] = BackgroundJob(
        "failed", KIND_REPO_PUSH, "Other", status=STATUS_FAILED, message="Diverged from origin/master",
    )
    notes = NotesPushMixin()
    reviewer, *_ = _controller(primary)
    reviewer.repository = GitReviewRepository()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()
    notes.open_queued_push_review()
    assert reviewer.workspace.root == earlier
    notes._notify_unpushed_push.assert_called_once()
    notice = notes._notify_unpushed_push.call_args.args[0]
    assert "other" in notice and "diverged" in notice.lower()
    reviewer.handle_key(ecodes.KEY_ESC)
    print(None)


def test_resolve_empty_review_queue_uses_refreshed_panel_status(monkeypatch):
    """Advance or skip repositories using the refreshed panel status while keeping snapshot requests.

    Parameters: monkeypatch - substitute push advancement.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_push as module
    from src.notes.job_queue import STATUS_FAILED, STATUS_QUEUED

    advance = Mock(return_value="published-sha")
    monkeypatch.setattr(module, "advance_review_push_queue", advance)
    panel = JobPanel(None, JobQueue())
    panel.sync_review_push = Mock()
    panel.review_push_jobs["/recovered"] = BackgroundJob(
        "r1", KIND_REPO_PUSH, "recovered", status=STATUS_QUEUED, message="Waiting to publish",
    )
    panel.review_push_jobs["/newly-failed"] = BackgroundJob(
        "r2", KIND_REPO_PUSH, "newly-failed", status=STATUS_FAILED, message="Worktree merge conflict",
    )
    rows = (
        ("/recovered", BackgroundJob(
            "r1", KIND_REPO_PUSH, "recovered", status=STATUS_FAILED, review_requests=("abc",),
        )),
        ("/newly-failed", BackgroundJob(
            "r2", KIND_REPO_PUSH, "newly-failed", status=STATUS_QUEUED, review_requests=("def",),
        )),
    )
    notes = NotesPushMixin()
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes._unpushed_push_runner = Mock()

    summary = notes._resolve_empty_review_queue(rows)
    assert advance.call_args_list == [call("/recovered", allowed=("abc",), runner=notes._unpushed_push_runner)]
    assert panel.sync_review_push.call_args_list == [call("/recovered", runner=notes._unpushed_push_runner)]
    assert "Published recovered" in summary
    assert "newly-failed: Worktree merge conflict" in summary
    print(None)
