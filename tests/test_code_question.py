"""Public keyboard dispatch for code questions."""

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from evdev import ecodes as keys

from src.hotkey import focus_probe
from src.code_review.models import ReviewWorkspace
from src.hotkey.focus_probe import FocusedKittyWindow
from tests.test_event_router_notes import _event, _router_with_chars


@pytest.mark.parametrize("origin", ["focus", "hover", "super", "review"])
def test_question(tmp_path, monkeypatch, origin):
    """Pin the question to the initiating window even after hover clears.
    Parameters: tmp_path - isolated store, monkeypatch - worker substitutions, origin - entry context.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=} {origin=}")
    router, _ = _router_with_chars(tmp_path, {keys.KEY_A: "a", keys.KEY_B: "b"})
    window = FocusedKittyWindow(42, 101, "Same title")
    monkeypatch.setattr(focus_probe, "active_kitty", window)
    workspace = ReviewWorkspace(tmp_path, "master", (), ())
    router._review = SimpleNamespace(active=origin == "review", workspace=workspace, file_index=0)
    target = {"session_id": "id", "tmux_name": "acc-right", "worktree": str(tmp_path),
              "title": "Same title", "kind": "codex"}
    if origin in ("hover", "super"):
        router.set_acc_hover_target(target)
    if origin == "super":
        assert router.route(_event(keys.KEY_LEFTMETA, 1))[0]
    visible, sent, unblock = threading.Event(), threading.Event(), threading.Event()
    overlay = MagicMock()
    overlay.present_corner_toast.side_effect = lambda *a, **kw: (visible.set(), unblock.wait(2))
    monkeypatch.setattr("src.hotkey.code_question.build_overlay_controller", lambda: overlay)
    submit = MagicMock(side_effect=lambda *a: sent.set())
    monkeypatch.setattr("src.hotkey.code_question.submit", submit)
    assert not router.route(_event(keys.KEY_F1, 1))[0]
    assert visible.wait(1)
    router.set_acc_hover_target({})
    if origin == "super":
        assert router.route(_event(keys.KEY_LEFTMETA, 0))[0]
    for code in (keys.KEY_ENTER, keys.KEY_A, keys.KEY_B, keys.KEY_BACKSPACE, keys.KEY_ENTER):
        assert not router.route(_event(code, 1))[0]
        assert not router.route(_event(code, 0))[0]
    assert not sent.is_set()
    unblock.set()
    assert sent.wait(1)
    question, source, _ = submit.call_args.args
    assert question == "a"
    if origin == "review":
        assert source.workspace == workspace
    elif origin == "focus":
        assert source.window == window
    else:
        assert source.target == target
    print(None)


def test_cancel_and_passthrough(tmp_path, monkeypatch):
    """Preserve normal F1 and stop capturing immediately on cancel or device loss.
    Parameters: tmp_path - isolated store, monkeypatch - focus and renderer doubles.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    router, _ = _router_with_chars(tmp_path, {keys.KEY_A: "a"})
    monkeypatch.setattr(focus_probe, "active_kitty", None)
    monkeypatch.setattr("src.hotkey.code_question.build_overlay_controller", MagicMock())
    assert router.route(_event(keys.KEY_F1, 1))[0]
    assert router.route(_event(keys.KEY_F1, 0))[0]
    monkeypatch.setattr(focus_probe, "active_kitty", FocusedKittyWindow(42, 101, "console"))
    for modifier in (keys.KEY_LEFTCTRL, keys.KEY_LEFTALT, keys.KEY_LEFTSHIFT):
        router.route(_event(modifier, 1))
        assert router.route(_event(keys.KEY_F1, 1))[0]
        router.route(_event(keys.KEY_F1, 0))
        router.route(_event(modifier, 0))
    for reset in (True, False):
        assert not router.route(_event(keys.KEY_F1, 1))[0]
        assert not router.route(_event(keys.KEY_A, 1))[0]
        assert not router.route(_event(keys.KEY_A, 0))[0]
        assert not router.route(_event(keys.KEY_F1, 0))[0]
        if reset:
            router.reset_after_input_loss(reason="test")
        else:
            assert not router.route(_event(keys.KEY_ESC, 1))[0]
        assert router.route(_event(keys.KEY_A, 1))[0]
        assert router.route(_event(keys.KEY_A, 0))[0]
    print(None)
