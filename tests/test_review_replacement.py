"""Desktop requests replace an open review through its normal Escape path."""

from dataclasses import replace
from unittest.mock import Mock

import pytest
from evdev import ecodes

from src.code_review.resume import ReviewStateStore
from src.hotkey import notes_mode_push
from tests.test_code_review_controller import _controller, _workspace
from tests.test_event_router_notes import _event, _router


@pytest.mark.parametrize("entry", ["focused", "hover", "super-hover", "taskbar", "badge", "queue"])
def test_replace_review(tmp_path, monkeypatch, entry):
    """Keep the first task's progress when opening a different desktop review.

    Parameters: tmp_path - isolated storage; monkeypatch - substitute status and Git; entry - desktop gesture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} entry={entry}")
    review, overlay, _, repo, _, completed = _controller(tmp_path)
    review.state_store = ReviewStateStore(tmp_path / "state" / "review.json")
    first, second = review.session_provider()
    target = tmp_path / "session-two"
    target.mkdir()
    second = replace(second, tmux_name="acc-two", review_worktrees=(str(target),))
    review.session_provider = lambda: [first, second]
    repo.completion_workspaces[target] = _workspace(target)
    router, _ = _router(tmp_path)
    router._review = router._notes.review_controller = review
    router._kitty_title_provider = lambda: "second - Other - feature/review"
    review.open_for_title("first - Demo - feature/review")
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_DOWN)
    assert review.file_index == 1 and review.line_index == 1
    overlay.calls.clear()
    workers = []
    router._notes._unpushed_push_thread_runner = workers.append
    if entry == "queue":
        router._notes.job_coordinator = Mock()
        router._notes.job_coordinator.panel.review_order.return_value = []
        router.open_queued_push_review()
    elif entry == "badge":
        row = {"tmux_name": "acc-two", "review_worktrees": [str(target)]}
        monkeypatch.setattr(notes_mode_push, "read_published_snapshot", lambda: {"entries": [row]})
        monkeypatch.setattr(notes_mode_push, "snapshot_is_fresh", lambda _: True)
        monkeypatch.setattr(notes_mode_push, "build_session_review_candidates", lambda *args, **kw: ())
        router.open_acc_session_review("acc-two")
        assert review.preparing_open
        workers.pop()()
    elif entry == "taskbar":
        router.open_acc_session_close("acc-two")
    else:
        if entry != "focused":
            router._kitty_title_provider = lambda: "first - Demo - feature/review"
            router.set_acc_hover_target({"title": "Shared", "tmux_name": "acc-two", "session_id": "two"})
        if entry == "super-hover":
            assert router.route(_event(ecodes.KEY_LEFTMETA, 1))[0]
        assert not router.route(_event(ecodes.KEY_F4, 1))[0]
        assert not router.route(_event(ecodes.KEY_F4, 0))[0]
        if entry == "super-hover":
            assert router.route(_event(ecodes.KEY_LEFTMETA, 0))[0]
    assert ("hide",) in overlay.calls
    assert review.active and not completed and not repo.commits
    if entry == "queue":
        assert review.preparing_open and len(workers) == 1
    else:
        assert review.sessions == [second] and review.workspace.root == target
    saved = ReviewStateStore(review.state_store.path).load()
    assert (saved.session_token, saved.file_path, saved.line_index) == ("one", "src/b.py", 1)
    assert saved.reviewed_files == ("src/a.py",)
    assert dict(saved.visited_pages) == {"src/a.py": (0,), "src/b.py": (0,)}
    review.open_for_title("first - Demo - feature/review")
    assert (review.file_index, review.line_index, review.reviewed_files) == (1, 1, {"src/a.py"})
    print(None)


def test_f4_supersedes_pending_taskbar_scan(tmp_path, monkeypatch):
    """Late scan results cannot replace the more recent focused request.

    Parameters: tmp_path - isolated review checkout; monkeypatch - substitute the taskbar snapshot.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    review, _, state, _, _, completed = _controller(tmp_path)
    router, _ = _router(tmp_path)
    router._review = router._notes.review_controller = review
    workers = []
    router._notes._unpushed_push_thread_runner = workers.append
    router._kitty_title_provider = lambda: "first - Demo - feature/review"
    row = {"tmux_name": "acc-old", "review_worktrees": [str(tmp_path)]}
    monkeypatch.setattr(notes_mode_push, "read_published_snapshot", lambda: {"entries": [row]})
    monkeypatch.setattr(notes_mode_push, "snapshot_is_fresh", lambda _: True)
    monkeypatch.setattr(notes_mode_push, "build_session_review_candidates", lambda *args, **kw: ())
    router.open_acc_session_review("acc-old")
    assert review.preparing_open
    assert router.route(_event(ecodes.KEY_A, 1))[0]
    assert router.route(_event(ecodes.KEY_A, 0))[0]
    assert not router.route(_event(ecodes.KEY_F4, 1))[0]
    workers.pop()()
    assert review.active and review.sessions[0].token == "one" and not review.loading
    assert not completed and not state.saved
    print(None)


def test_replacement_frames_keep_hide_before_show(tmp_path):
    """Preserve the outgoing hide when a click queues the next frame immediately.

    Parameters: tmp_path - isolated review checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review, overlay, state, _, _, _ = _controller(tmp_path)
    review.open_for_title("first - Demo - feature/review")
    overlay.calls.clear()
    pending = []
    review.submit = pending.append
    router, _ = _router(tmp_path)
    router._review = router._notes.review_controller = review
    scans = []
    router._notes._unpushed_push_thread_runner = scans.append
    router.open_acc_session_review("acc-two")
    router.open_acc_session_review("acc-three")
    assert len(scans) == 2 and not state.saved
    for work in pending:
        work()
    assert [call[0] for call in overlay.calls if call[0] in ("show", "hide")] == ["hide", "show"]
    assert len(state.saved) == 1 and state.saved[0].session_token == "one"
    print(None)


@pytest.mark.parametrize("source", ["queue", "terminal"])
def test_f4_saves_taskbar_patch_without_submitting(tmp_path, monkeypatch, source):
    """Leave a partly read committed patch for a focused task without approving it.

    Parameters: tmp_path - isolated review checkout; monkeypatch - substitute Git; source - click source.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} source={source}")
    from tests.test_review_scan_window import click_review

    click, review, workers, _, _ = click_review(tmp_path, monkeypatch, source)
    review.state_store = ReviewStateStore(tmp_path / "state" / "review.json")
    click()
    workers.pop()()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_DOWN)
    router, _ = _router(tmp_path)
    router._review = review
    router._kitty_title_provider = lambda: "first - Demo - feature/review"
    assert not router.route(_event(ecodes.KEY_F4, 1))[0]
    assert review.active and review.sessions[0].token == "one" and not workers
    saved = review.state_store.load()
    assert (saved.mode, saved.file_path, saved.line_index) == ("push", "src/b.py", 1)
    assert saved.reviewed_files == ("src/a.py",)
    print(None)
