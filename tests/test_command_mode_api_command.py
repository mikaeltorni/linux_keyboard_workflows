"""Tests for api_command overlay lifecycle in CommandModeController."""

from __future__ import annotations

from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.command_mode import CommandModeController
from src.hotkey_binding import HotkeyBinding
from src.keyboard.translator import KeyTranslator


class _RecordingOverlay:
    def __init__(self):
        self.updates: list[str] = []
        self.hidden = False

    def show(self, initial_text="", centered=False):
        pass

    def update(self, text):
        self.updates.append(text)

    def hide(self):
        self.hidden = True

    def set_color(self, color):
        pass


def _binding():
    return HotkeyBinding(
        sequence="ac",
        action="api_command",
        description="api command",
        overlay_color="rgba(22, 138, 90, 0.92)",
    )


def _enter_event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def test_api_command_submit_keeps_overlay_open_with_generating_status():
    overlay = _RecordingOverlay()
    controller = CommandModeController(
        translator=KeyTranslator(),
        overlay=overlay,
        logger=MagicMock(),
    )
    binding = _binding()
    controller.enter(binding)
    controller.buffer = "generate sudo command"
    controller.cursor = len(controller.buffer)
    controller.handle(_enter_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.awaiting
    assert controller.active
    assert overlay.hidden is False
    assert overlay.updates
    rendered = overlay.updates[-1]
    assert "generating" in rendered.lower()
    assert "\n" in rendered


def test_set_status_updates_overlay_below_prompt():
    overlay = _RecordingOverlay()
    controller = CommandModeController(
        translator=KeyTranslator(),
        overlay=overlay,
        logger=MagicMock(),
    )
    controller.enter(_binding())
    controller._enter_awaiting("generate sudo command", "§ac: generating…")

    controller.set_status("§ac: pasted")

    assert overlay.updates[-1].endswith("§ac: pasted")
    assert "generate sudo command" in overlay.updates[-1]


def test_finish_awaiting_closes_overlay():
    overlay = _RecordingOverlay()
    controller = CommandModeController(
        translator=KeyTranslator(),
        overlay=overlay,
        logger=MagicMock(),
    )
    controller.enter(_binding())
    controller._enter_awaiting("prompt", "§ac: generating…")

    controller.finish_awaiting()

    assert controller.awaiting is False
    assert controller.active is False
    assert overlay.hidden is True