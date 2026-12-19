"""Tests for test_code_review_controller: side scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_side_push_is_independent_nonblocking_and_uses_shared_push(monkeypatch, tmp_path):
    """Vibe P queues one checkout, never Done; job results cannot steal a menu."""
    from src.notes.project_unpushed import UnpushedPushCandidate, UnpushedPushPlan

    controller, overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    controller.vibe_project_names = {"demo"}
    jobs, scans, pushed = [], [], []
    controller.job_coordinator = SimpleNamespace(enqueue=lambda **job: jobs.append(job))
    candidate = UnpushedPushCandidate(str(tmp_path), "Demo", "org/demo", 1, "public", ())
    monkeypatch.setattr(controller_module, "compute_unpushed_count", lambda path: 1)
    monkeypatch.setattr(controller_module, "build_unpushed_push_plan", lambda rows, **kw: UnpushedPushPlan("public_preview", (candidate,)))
    monkeypatch.setattr(controller_module, "push_unpushed_repos", lambda items, **kw: pushed.extend(items) or [(str(tmp_path), True, "ok")])
    controller.open_for_title("first - Demo - feature/review")
    assert "P = push" in overlay.last_text()
    controller.submit = scans.append
    controller.handle_key(ecodes.KEY_P)
    assert pushed == jobs == completed == []
    while scans:
        scans.pop(0)()
    assert controller.active is False
    assert len(jobs) == 1
    controller.submit = lambda work: work()
    controller.open_for_note("note-2")
    jobs[0]["work"](lambda percent, message: None)
    assert pushed == [candidate]
    assert completed == []
    assert controller.sessions[0].note_id == "note-2"
    assert controller.active




def test_side_push_nonvibe_requires_committed_diff_review(monkeypatch, tmp_path):
    """P opens the shared push reviewer, not task completion or a direct push."""
    from src.notes.project_unpushed import UnpushedPushCandidate, UnpushedPushPlan

    controller, _overlay, _state, repo, _cursor, completed = _controller(tmp_path)
    jobs = []
    controller.job_coordinator = SimpleNamespace(enqueue=lambda **job: jobs.append(job))
    repo.load_unpushed_workspace = lambda path, **_kwargs: repo.workspace
    candidate = UnpushedPushCandidate(str(tmp_path), "Demo", "org/demo", 1, "private", ())
    monkeypatch.setattr(controller_module, "compute_unpushed_count", lambda path: 1)
    monkeypatch.setattr(controller_module, "build_unpushed_push_plan", lambda rows, **kw: UnpushedPushPlan("private_direct", (candidate,)))
    controller.open_for_note("note-1")
    controller.handle_key(ecodes.KEY_P)
    assert controller._push_review
    controller.handle_key(ecodes.KEY_ENTER)
    assert jobs == completed == []
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert len(jobs) == 1
    assert completed == []




def test_side_push_cancelled_scan_cannot_reopen_review(monkeypatch, tmp_path):
    """Esc during preparation invalidates the outstanding push request."""
    from src.notes.project_unpushed import UnpushedPushCandidate, UnpushedPushPlan

    controller, _overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    jobs, scans = [], []
    controller.job_coordinator = SimpleNamespace(enqueue=lambda **job: jobs.append(job))
    candidate = UnpushedPushCandidate(str(tmp_path), "Demo", "org/demo", 1, "public", ())
    monkeypatch.setattr(controller_module, "compute_unpushed_count", lambda path: 1)
    monkeypatch.setattr(controller_module, "build_unpushed_push_plan", lambda rows, **kw: UnpushedPushPlan("public_preview", (candidate,)))
    controller.open_for_note("note-1")
    controller.submit = scans.append
    controller.handle_key(ecodes.KEY_P)
    controller.handle_key(ecodes.KEY_ESC)
    while scans:
        scans.pop(0)()
    assert not controller.active
    assert jobs == completed == []




def test_side_push_missing_upstream_preserves_done_choice(monkeypatch, tmp_path):
    """An unavailable upstream explains the failure without completing a note."""
    controller, overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    jobs = []
    controller.job_coordinator = SimpleNamespace(enqueue=lambda **job: jobs.append(job))
    controller.vibe_project_names = {"demo"}
    monkeypatch.setattr(controller_module, "compute_unpushed_count", lambda path: None)
    controller.open_for_title("first - Demo - feature/review")
    controller.handle_key(ecodes.KEY_P)
    assert "upstream unavailable" in overlay.last_text()
    assert controller.pending_vibe_complete == ("note-1",)
    assert controller.loading is False
    assert jobs == completed == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert len(jobs) == 1
    assert jobs[0]["kind"] == "task_complete"




def test_side_push_after_review_targets_selected_checkout_and_blocks_enter_during_scan(monkeypatch, tmp_path):
    """P beside Done retains the reviewed checkout and cannot complete mid-scan."""
    from dataclasses import replace

    controller, overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    jobs, scans, paths = [], [], []
    controller.job_coordinator = SimpleNamespace(enqueue=lambda **job: jobs.append(job))
    controller.open_for_note("note-1")
    session = controller.sessions[0]
    controller.sessions[0] = replace(session, project_path=str(tmp_path / "original"))
    controller._apply_accept_pending(controller.sessions[0], "abc123", "reviewed")
    assert "P = push" in overlay.last_text()
    monkeypatch.setattr(controller_module, "compute_unpushed_count", lambda path: paths.append(path) or 0)
    controller.submit = scans.append
    controller.handle_key(ecodes.KEY_P)
    controller.handle_key(ecodes.KEY_ENTER)
    while scans:
        scans.pop(0)()
    assert paths == [str(tmp_path)]
    assert "No unpushed commits" in overlay.last_text()
    assert completed == jobs == []
    assert controller.pending_completion is not None




def test_side_push_failure_is_reported_on_job_without_reopening(monkeypatch, tmp_path):
    """The shared panel receives the actual push failure and the task stays put."""
    import pytest
    from src.notes.project_unpushed import UnpushedPushCandidate

    controller, _overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    jobs = []
    controller.job_coordinator = SimpleNamespace(enqueue=lambda **job: jobs.append(job))
    monkeypatch.setattr(controller_module, "push_unpushed_repos", lambda *args, **kw: [(str(tmp_path), False, "remote rejected")])
    controller._queue_side_push(UnpushedPushCandidate(str(tmp_path), "Demo", "org/demo", 1, "public", ()))
    with pytest.raises(RuntimeError, match="remote rejected"):
        jobs[0]["work"](lambda percent, message: None)
    assert not controller.active
    assert completed == []
