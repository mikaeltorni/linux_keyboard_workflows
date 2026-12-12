"""Exercise the taskbar's batch review from queue selection through approval."""

import socket
from types import SimpleNamespace
from unittest.mock import Mock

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
    print(None)


def test_batch_reviews_bottom_row_first_and_leaves_sessions_open(tmp_path, monkeypatch):
    """Require approval for each opened diff and keep its session on cancellation or push.

    Parameters: tmp_path - isolated review checkout; monkeypatch - substitute Git and session effects.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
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
    panel.review_push_jobs.update({
        "/top": BackgroundJob("top", KIND_REPO_PUSH, "Top"),
        "/bottom": BackgroundJob("bottom", KIND_REPO_PUSH, "Bottom"),
    })
    notes = NotesPushMixin()
    reviewer, _, _, _, _, completed = _controller(tmp_path)
    reviewer._queue_unpushed_load = Mock()
    reviewer.focus_queued_review = Mock()
    reviewer.close_session = Mock()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    workers = []
    notes._unpushed_push_thread_runner = workers.append
    notes._unpushed_push_runner = Mock()
    notes._notify_unpushed_push = Mock()
    notes._push_acc_reviewed_candidate = Mock()

    notes.open_queued_push_review()
    candidates.assert_not_called()
    workers.pop()()
    assert reviewer._push_candidate is lower
    assert ("show", "", True) in reviewer.overlay.calls
    assert "Queued review 1/2" in reviewer.overlay.last_text()
    assert reviewer._push_closes_task is False
    notes._push_acc_reviewed_candidate.assert_not_called()
    reviewer.workspace = SimpleNamespace(files=(), viewing_published=False, published_files=())
    reviewer.loading = False
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert reviewer.active is False
    workers.pop()()
    notes._push_acc_reviewed_candidate.assert_called_once_with(lower)
    assert reviewer._push_candidate is upper
    assert "Queued review 2/2" in reviewer.overlay.last_text()
    assert reviewer._push_closes_task is False
    reviewer.handle_key(ecodes.KEY_ESC)
    assert not reviewer.active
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
