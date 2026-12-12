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
    assert reviewer._push_closes_task is False
    notes._push_acc_reviewed_candidate.assert_not_called()
    reviewer.workspace = SimpleNamespace(files=(), viewing_published=False, published_files=())
    reviewer.loading = False
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert reviewer.active is False
    workers.pop()()
    notes._push_acc_reviewed_candidate.assert_called_once_with(lower)
    assert reviewer._push_candidate is upper
    assert reviewer._push_closes_task is False
    reviewer.handle_key(ecodes.KEY_ESC)
    assert not reviewer.active
    assert not workers
    reviewer.close_session.assert_not_called()
    assert not completed
    print(None)
