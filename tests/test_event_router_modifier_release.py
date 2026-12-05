"""Regression tests for modifier-release handling in EventRouter.

Reproduces the stuck-AltGr bug: when a section-trigger key is pressed while a
modifier (e.g. AltGr / RIGHTALT) is physically held, the modifier's release
arrived while a capture was active and used to be swallowed, leaving the
modifier stuck down so every subsequent key produced its AltGr-level symbol.
"""

import os
import sys
from unittest.mock import MagicMock

import pytest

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


def _make_router(section_keycode: int) -> EventRouter:
    translator = MagicMock()
    # No captured key maps to a character, so capture flushes rather than matches.
    translator.keycode_to_char.return_value = None
    return EventRouter(
        section_keycodes=[section_keycode],
        section_chars=[],
        bindings=[],
        translator=translator,
    )


def test_modifier_release_is_forwarded_while_capture_active():
    """AltGr release held across a section-trigger press must be forwarded."""
    section = ecodes.KEY_102ND  # the <>| key, auto-selected as a section trigger
    router = _make_router(section)

    # 1. AltGr DOWN (capture inactive) -> forwarded, recorded as held
    forward, _, _ = router.route(_event(ecodes.KEY_RIGHTALT, 1))
    assert forward is True

    # 2. Section key DOWN -> starts capture, suppressed
    forward, _, _ = router.route(_event(section, 1))
    assert forward is False
    assert router._context.active is True

    # 3. Section key UP -> suppressed (it was never forwarded)
    forward, _, _ = router.route(_event(section, 0))
    assert forward is False

    # 4. AltGr UP while capture still active -> MUST forward (regression)
    forward, _, _ = router.route(_event(ecodes.KEY_RIGHTALT, 0))
    assert forward is True, "AltGr release was swallowed -> modifier stuck down"
    assert ecodes.KEY_RIGHTALT not in router._modifiers.forwarded_down


def test_unforwarded_key_release_still_suppressed_during_capture():
    """Releases of keys not pressed into the OS stay suppressed mid-capture."""
    section = ecodes.KEY_GRAVE
    router = _make_router(section)

    router.route(_event(section, 1))  # start capture
    assert router._context.active is True

    # A key whose press was never forwarded -> its release stays suppressed
    forward, _, _ = router.route(_event(ecodes.KEY_A, 0))
    assert forward is False


def test_input_loss_reset_returns_replacement_keyboard_to_normal_forwarding():
    """A § capture and held modifier from a vanished keyboard must be discarded."""
    section = ecodes.KEY_102ND
    router = _make_router(section)
    router.route(_event(ecodes.KEY_RIGHTALT, 1))
    router.route(_event(section, 1))
    assert router._context.active is True
    assert router._modifiers.alt_pressed is True

    router.reset_after_input_loss(reason="input device topology changed")

    assert router._context.active is False
    assert router._modifiers.alt_pressed is False
    assert router._modifiers.forwarded_down == set()
    forward, binding, flush = router.route(_event(ecodes.KEY_A, 1))
    assert (forward, binding, flush) == (True, None, None)


@pytest.mark.parametrize("meta", [ecodes.KEY_LEFTMETA, ecodes.KEY_RIGHTMETA])
@pytest.mark.parametrize("release_super_first", [False, True])
@pytest.mark.parametrize("translated_trigger", [False, True])
def test_super_section_passes_through_without_capture(meta, release_super_first, translated_trigger):
    """Super plus the above-Tab key belongs to the desktop, including releases."""
    section = ecodes.KEY_GRAVE
    router = _make_router(section if not translated_trigger else ecodes.KEY_102ND)
    if translated_trigger:
        router.section_chars = {"§"}
        router.translator.keycode_to_char.side_effect = lambda key: "§" if key == section else None
    assert router.route(_event(meta, 1)) == (True, None, None)
    for value in (1, 2):
        assert router.route(_event(section, value)) == (True, None, None)
        assert router._context.active is False
    order = (meta, section) if release_super_first else (section, meta)
    for key in order:
        assert router.route(_event(key, 0)) == (True, None, None)
    assert not router._modifiers.forwarded_down
    assert not router._modifiers.meta_pressed
    # Bare section still starts its usual sequence after the desktop chord.
    assert router.route(_event(section, 1)) == (False, None, None)
    assert router._context.active


def test_super_section_does_not_restart_an_existing_prefix():
    router = _make_router(ecodes.KEY_GRAVE)
    router.route(_event(ecodes.KEY_LEFTMETA, 1))
    router._context.active = True
    router._context.buffer = "partial"
    assert router.route(_event(ecodes.KEY_GRAVE, 1)) == (True, None, None)
    assert router._context.buffer == "partial"
    assert router.route(_event(ecodes.KEY_GRAVE, 0)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_LEFTMETA, 0)) == (True, None, None)


@pytest.mark.parametrize("release_alt_first", [False, True])
@pytest.mark.parametrize("translated_trigger", [False, True])
def test_alt_section_passes_through_without_capture(release_alt_first, translated_trigger):
    """Alt+§ belongs to the desktop shortcut, including both key releases."""
    section = ecodes.KEY_GRAVE
    router = _make_router(section if not translated_trigger else ecodes.KEY_102ND)
    if translated_trigger:
        router.section_chars = {"§"}
        router.translator.keycode_to_char.side_effect = lambda key: "§" if key == section else None
    assert router.route(_event(ecodes.KEY_LEFTALT, 1)) == (True, None, None)
    for value in (1, 2):
        assert router.route(_event(section, value)) == (True, None, None)
        assert router._context.active is False
    release_order = (
        (ecodes.KEY_LEFTALT, section)
        if release_alt_first
        else (section, ecodes.KEY_LEFTALT)
    )
    for key in release_order:
        assert router.route(_event(key, 0)) == (True, None, None)
    assert not router._modifiers.forwarded_down
    assert not router._modifiers.alt_pressed
    assert router.route(_event(section, 1)) == (False, None, None)
    assert router._context.active


def test_alt_section_does_not_restart_an_existing_prefix():
    router = _make_router(ecodes.KEY_GRAVE)
    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router._context.active = True
    router._context.buffer = "partial"
    assert router.route(_event(ecodes.KEY_GRAVE, 1)) == (True, None, None)
    assert router._context.buffer == "partial"
    assert router.route(_event(ecodes.KEY_GRAVE, 0)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_LEFTALT, 0)) == (True, None, None)
