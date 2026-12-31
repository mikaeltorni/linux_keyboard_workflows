"""Keyboard feedback on the green F4 card, with desktop effects isolated."""

from dataclasses import replace
from unittest.mock import patch

import pytest
from evdev import ecodes

from src.code_review.controller import VIBE_COMPLETE_OVERLAY_COLOR as GREEN
from src.notes.default_branch_review import record_default_review
from src.notes.project_unpushed import build_session_review_candidates
from tests.test_code_review_controller_support import _controller
from tests.test_default_branch_review_enter import _session
from tests.test_default_branch_review_support import deliveries
from tests.test_event_router_notes import _event, _router


@pytest.mark.parametrize("target", ["focused", "hovered", "super"])
def test_f4_warns_on_blocked_typing(tmp_path, deliveries, target):
    """Press F4 through the live router and type into the reviewed push prompt.
    Parameters: tmp_path - isolated runtime; deliveries - local Git history; target - F4 activation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} deliveries={deliveries} target={target}")
    primary, _, earlier, *_ = deliveries
    candidate, = build_session_review_candidates((earlier,))
    assert record_default_review(candidate)
    review, overlay, _ = _session(earlier, primary)
    router, _ = _router(tmp_path)
    router._review = review
    router._kitty_title_provider = lambda: "Selected" if target == "focused" else "Wrong focused title"
    if target != "focused":
        router.set_acc_hover_target({"session_id": "selected", "tmux_name": "acc-selected",
                                     "title": "Selected", "kind": "codex", "worktree": str(earlier)})
    if target == "super":
        router.route(_event(ecodes.KEY_LEFTMETA, 1))
    assert router.route(_event(ecodes.KEY_F4, 1)) == (False, None, None)
    if target == "super":
        assert router.route(_event(ecodes.KEY_LEFTMETA, 0)) == (True, None, None)
    assert overlay.last_color() == GREEN and "Enter = push or queue" in overlay.last_text()
    original = overlay.last_text()
    jobs = []
    review.submit = jobs.append
    with patch("src.sound_player.SoundPlayer.play") as play, patch("threading.Timer") as timer:
        assert router.route(_event(ecodes.KEY_X, 1)) == (False, None, None)
        play.assert_not_called()
        assert jobs
        while jobs:
            jobs.pop(0)()
        play.assert_called_once()
        assert overlay.last_color() != GREEN and overlay.last_text() == original
        review.job_coordinator.enqueue.assert_not_called()
        review.handle_key(ecodes.KEY_Y)
        assert not jobs
        restore = timer.call_args.args[1]
        if target == "super":
            review.handle_key(ecodes.KEY_ESC)
        restore()
        while jobs:
            jobs.pop(0)()
        if target != "super":
            assert overlay.last_color() == GREEN
            review.handle_key(ecodes.KEY_ENTER)
            while jobs:
                jobs.pop(0)()
            review.job_coordinator.enqueue.assert_called_once()
        else:
            assert overlay.last_color() is None
            review.job_coordinator.enqueue.assert_not_called()
        assert not review.active
        play.assert_called_once()
    print(None)


@pytest.mark.parametrize("mode", ["vibe", "taskbar", "review", "archive"])
def test_warning_is_limited_to_f4_confirmation(tmp_path, mode):
    """Keep normal shortcuts, review and other entry points quiet.
    Parameters: tmp_path - isolated checkout; mode - prompt origin or view.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} mode={mode}")
    review, overlay, *_ = _controller(tmp_path)
    session = replace(review.session_provider()[0], tmux_name="acc-selected")
    review.session_provider = lambda: [session]
    if mode != "review":
        review.vibe_project_names = {"demo"}
    if mode == "taskbar":
        router, _ = _router(tmp_path)
        router._review = review
        router.open_acc_session_close(session.tmux_name)
    elif mode == "archive":
        review.archive_note = lambda note_id: True
        review.open_for_title_action("first", "archive", tmux_name=session.tmux_name)
    else:
        review.open_for_title("first", tmux_name=session.tmux_name)
    assert review.active
    assert (overlay.last_color() == GREEN) == (mode in ("vibe", "taskbar"))
    with patch("src.sound_player.SoundPlayer.play") as play, patch("threading.Timer"):
        review.handle_key(ecodes.KEY_LEFTSHIFT)
        play.assert_not_called()
        review.handle_key(ecodes.KEY_B)
        review.handle_key(ecodes.KEY_ESC)
        assert not review.active
        assert play.call_count == int(mode == "vibe")
    print(None)
