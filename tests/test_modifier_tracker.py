"""Direct tests for ModifierTracker held-key and forwarded-key bookkeeping.

ModifierTracker isolates the modifier/forwarded-key state that EventRouter used
to keep inline: which Ctrl/Shift keys are held, and which keycodes have been
forwarded to the OS and not yet released. These tests pin that behavior so the
router can delegate to it without changing observable routing decisions.
"""

import os
import sys
from unittest.mock import MagicMock

from evdev import ecodes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.modifier_tracker import ModifierTracker  # noqa: E402


def _event(code: int, value: int):
    """Build a minimal EV_KEY event stand-in."""
    ev = MagicMock()
    ev.type = ecodes.EV_KEY
    ev.code = code
    ev.value = value
    return ev


def test_initial_state_is_empty():
    """A fresh tracker reports no held modifiers and no forwarded keys."""
    tracker = ModifierTracker()
    assert tracker.ctrl_pressed is False
    assert tracker.alt_pressed is False
    assert tracker.shift_down == set()
    assert tracker.forwarded_down == set()


def test_ctrl_press_and_release_toggles_flag():
    """Observing Ctrl down then up flips ctrl_pressed on then off."""
    tracker = ModifierTracker()
    for code in (ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL):
        tracker.observe(_event(code, 1))
        assert tracker.ctrl_pressed is True
        tracker.observe(_event(code, 0))
        assert tracker.ctrl_pressed is False


def test_alt_press_and_release_toggles_flag():
    """Either Alt key drives the inline notes time-adjustment modifier."""
    tracker = ModifierTracker()
    for code in (ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT):
        tracker.observe(_event(code, 1))
        assert tracker.alt_pressed is True
        tracker.observe(_event(code, 0))
        assert tracker.alt_pressed is False


def test_shift_down_tracks_each_held_key():
    """Each held Shift keycode is added and removed independently."""
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_LEFTSHIFT, 1))
    tracker.observe(_event(ecodes.KEY_RIGHTSHIFT, 1))
    assert tracker.shift_down == {ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT}
    tracker.observe(_event(ecodes.KEY_LEFTSHIFT, 0))
    assert tracker.shift_down == {ecodes.KEY_RIGHTSHIFT}


def test_observe_ignores_non_modifier_keys():
    """Non Ctrl/Shift keys leave modifier state untouched."""
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_A, 1))
    assert tracker.ctrl_pressed is False
    assert tracker.shift_down == set()


def test_autorepeat_keeps_modifier_held():
    """An autorepeat (value 2) neither sets nor clears held state."""
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_LEFTSHIFT, 1))
    tracker.observe(_event(ecodes.KEY_LEFTSHIFT, 2))
    assert tracker.shift_down == {ecodes.KEY_LEFTSHIFT}


def test_note_forwarded_records_press_and_clears_release():
    """A forwarded press is remembered until its matching release."""
    tracker = ModifierTracker()
    tracker.note_forwarded(_event(ecodes.KEY_RIGHTALT, 1))
    assert tracker.is_forwarded_down(ecodes.KEY_RIGHTALT)
    assert tracker.forwarded_down == {ecodes.KEY_RIGHTALT}
    tracker.note_forwarded(_event(ecodes.KEY_RIGHTALT, 0))
    assert not tracker.is_forwarded_down(ecodes.KEY_RIGHTALT)
    assert tracker.forwarded_down == set()


def test_note_forwarded_ignores_autorepeat():
    """Autorepeat events do not alter the forwarded-key set."""
    tracker = ModifierTracker()
    tracker.note_forwarded(_event(ecodes.KEY_RIGHTALT, 1))
    tracker.note_forwarded(_event(ecodes.KEY_RIGHTALT, 2))
    assert tracker.forwarded_down == {ecodes.KEY_RIGHTALT}


def test_release_of_unknown_key_is_safe():
    """Releasing a key that was never forwarded is a harmless no-op."""
    tracker = ModifierTracker()
    tracker.note_forwarded(_event(ecodes.KEY_A, 0))
    assert tracker.forwarded_down == set()


def test_reset_after_input_loss_clears_transient_keys_but_preserves_caps_lock():
    """A replacement keyboard must not inherit held state from a lost device."""
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_LEFTCTRL, 1))
    tracker.observe(_event(ecodes.KEY_RIGHTALT, 1))
    tracker.observe(_event(ecodes.KEY_LEFTSHIFT, 1))
    tracker.observe(_event(ecodes.KEY_CAPSLOCK, 1))
    tracker.note_forwarded(_event(ecodes.KEY_A, 1))

    tracker.reset_after_input_loss()

    assert tracker.ctrl_pressed is False
    assert tracker.alt_pressed is False
    assert tracker.shift_down == set()
    assert tracker.forwarded_down == set()
    assert tracker.caps_lock is True


def test_meta_press_and_release_toggles_flag():
    """Observing Super/Meta down then up flips meta_pressed on then off."""
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_LEFTMETA, 1))
    assert tracker.meta_pressed is True
    assert ecodes.KEY_LEFTMETA in tracker.meta_down
    tracker.observe(_event(ecodes.KEY_LEFTMETA, 0))
    assert tracker.meta_pressed is False
    assert tracker.meta_down == set()


def test_meta_autorepeat_keeps_flag_held():
    """An autorepeat (value 2) for Super leaves it held, like other modifiers."""
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_RIGHTMETA, 1))
    tracker.observe(_event(ecodes.KEY_RIGHTMETA, 2))
    assert tracker.meta_pressed is True


def test_reset_after_input_loss_clears_meta():
    """A device replacement clears held Super state along with the others."""
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_LEFTMETA, 1))
    tracker.reset_after_input_loss()
    assert tracker.meta_pressed is False
    assert tracker.meta_down == set()
