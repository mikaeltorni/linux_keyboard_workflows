"""Regression tests for aborted-capture flushes typing the section trigger.

Reproduces the spurious-§ bug: every aborted § capture (Esc cancel, a second §
tap, an unmatched key, or a charless key such as Meta) flushed the captured
keycodes *including the § trigger itself*, so the keystroke emitter replayed
the trigger and typed a literal § into the focused application.
"""

import os
import sys
from unittest.mock import MagicMock

from evdev import ecodes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.event_router import EventRouter  # noqa: E402


def _event(code: int, value: int):
    """Build a minimal EV_KEY event stand-in."""
    ev = MagicMock()
    ev.type = ecodes.EV_KEY
    ev.code = code
    ev.value = value
    return ev


def _make_router(section_keycode: int, chars: dict[int, str] | None = None) -> EventRouter:
    translator = MagicMock()
    mapping = chars or {}
    translator.keycode_to_char.side_effect = lambda code: mapping.get(code)
    return EventRouter(
        section_keycodes=[section_keycode],
        section_chars=[],
        bindings=[],
        translator=translator,
    )


def test_esc_cancels_capture_silently():
    """Esc during capture must cancel without flushing the § trigger."""
    section = ecodes.KEY_GRAVE
    router = _make_router(section)

    router.route(_event(section, 1))
    assert router._context.active is True

    forward, binding, flush = router.route(_event(ecodes.KEY_ESC, 1))
    assert forward is False
    assert binding is None
    assert not flush, f"Esc cancel replayed keycodes into the OS: {flush}"
    assert router._context.active is False


def test_double_section_tap_restarts_capture_without_typing():
    """A second § tap mid-capture restarts capture instead of flushing [§, §]."""
    section = ecodes.KEY_GRAVE
    router = _make_router(section)

    router.route(_event(section, 1))
    assert router._context.active is True

    forward, binding, flush = router.route(_event(section, 1))
    assert forward is False
    assert binding is None
    assert not flush, f"double § tap replayed keycodes into the OS: {flush}"
    assert router._context.active is True
    assert router._context.buffer == ""
    assert router._context.captured_keycodes == [section]


def test_unmatched_key_flush_drops_section_trigger():
    """Flushing an unmatched sequence must not replay the § trigger keycode."""
    section = ecodes.KEY_GRAVE
    router = _make_router(section, chars={ecodes.KEY_0: "0"})

    router.route(_event(section, 1))
    assert router._context.active is True

    # '0' matches no binding (bindings=[]), so the capture flushes.
    forward, binding, flush = router.route(_event(ecodes.KEY_0, 1))
    assert forward is False
    assert binding is None
    assert flush == [ecodes.KEY_0]
    assert section not in (flush or [])
    assert router._context.active is False


def test_charless_key_flush_drops_section_trigger():
    """A charless key (e.g. Meta) aborts capture without replaying the trigger.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    section = ecodes.KEY_GRAVE
    router = _make_router(section)

    router.route(_event(section, 1))
    assert router._context.active is True

    forward, binding, flush = router.route(_event(ecodes.KEY_LEFTMETA, 1))
    assert forward is False
    assert binding is None
    assert flush == [ecodes.KEY_LEFTMETA]
    assert section not in (flush or [])
    assert router._context.active is False
    print(None)
