"""Tests for src/hotkey/bind_directory_mode.py — bind overlay controller."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.bind_directory_mode import BindDirectoryModeController

CHAR_MAP = {
    ecodes.KEY_L: "l",
    ecodes.KEY_O: "o",
    ecodes.KEY_Q: "q",
    ecodes.KEY_W: "w",
}


def _event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def _write_config(tmp_path: Path, bindings: list[dict] | None = None) -> Path:
    config_path = tmp_path / "default.json"
    config_path.write_text(
        json.dumps({"section_keycodes": ["KEY_GRAVE"], "bindings": bindings or []}),
        encoding="utf-8",
    )
    return config_path


def _controller(tmp_path, *, cwd="/tmp/example", bind_runner=None, config_path=None):
    overlay = MagicMock()
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: CHAR_MAP.get(code)
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    return (
        BindDirectoryModeController(
            config_path=str(config_path or (tmp_path / "default.json")),
            translator=translator,
            overlay=overlay,
            cwd_resolver=lambda: cwd,
            bind_runner=bind_runner or (lambda sequence, path, config, replace=False: 0),
            logger=MagicMock(),
        ),
        overlay,
    )


def test_enter_shows_resolved_cwd(tmp_path):
    controller, overlay = _controller(tmp_path, cwd="/tmp/my-terminal")
    controller.enter()
    assert controller.active is True
    assert controller.target_path == "/tmp/my-terminal"
    overlay.show.assert_called_once()
    rendered = overlay.update.call_args[0][0]
    assert "/tmp/my-terminal" in rendered


def test_submit_calls_bind_runner_with_sequence_and_cwd(tmp_path):
    calls = []

    def bind_runner(sequence, path, config_path, replace=False):
        calls.append((sequence, path, config_path, replace))
        return 0

    controller, overlay = _controller(tmp_path, cwd="/tmp/example", bind_runner=bind_runner)
    controller.enter()
    for code in (ecodes.KEY_L, ecodes.KEY_O, ecodes.KEY_Q, ecodes.KEY_W):
        controller.handle(_event(code), shift_down=set(), ctrl_down=False, caps_lock=False)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=False, caps_lock=False)

    assert calls == [("loqw", "/tmp/example", str(tmp_path / "default.json"), False)]
    assert controller.active is False
    overlay.hide.assert_called_once()


def test_submit_failure_keeps_overlay_open(tmp_path):
    controller, overlay = _controller(
        tmp_path,
        bind_runner=lambda sequence, path, config_path, replace=False: 1,
    )
    controller.enter()
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), ctrl_down=False, caps_lock=False)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=False, caps_lock=False)

    assert controller.active is True
    rendered = overlay.update.call_args[0][0]
    assert "duplicate" in rendered.lower() or "conflict" in rendered.lower()


def test_typing_existing_sequence_shows_existing_binding(tmp_path):
    config_path = _write_config(
        tmp_path,
        [{"sequence": "loqw", "description": "old", "action": "change_directory", "path": "/tmp/old"}],
    )
    controller, overlay = _controller(tmp_path, cwd="/tmp/new", config_path=config_path)
    controller.enter()
    for code in (ecodes.KEY_L, ecodes.KEY_O, ecodes.KEY_Q, ecodes.KEY_W):
        controller.handle(_event(code), shift_down=set(), ctrl_down=False, caps_lock=False)

    rendered = overlay.update.call_args[0][0]
    assert "/tmp/old" in rendered
    assert "loqw" in rendered


def test_submit_existing_sequence_replaces_old_binding(tmp_path):
    config_path = _write_config(
        tmp_path,
        [{"sequence": "loqw", "description": "old", "action": "change_directory", "path": "/tmp/old"}],
    )
    calls = []

    def bind_runner(sequence, path, config_path, replace=False):
        calls.append((sequence, path, config_path, replace))
        return 0

    controller, overlay = _controller(
        tmp_path,
        cwd="/tmp/new",
        bind_runner=bind_runner,
        config_path=config_path,
    )
    controller.enter()
    for code in (ecodes.KEY_L, ecodes.KEY_O, ecodes.KEY_Q, ecodes.KEY_W):
        controller.handle(_event(code), shift_down=set(), ctrl_down=False, caps_lock=False)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=False, caps_lock=False)

    assert calls == [("loqw", "/tmp/new", str(config_path), True)]
    assert controller.active is False
    overlay.hide.assert_called_once()


def test_backspace_clears_existing_binding_indicator(tmp_path):
    config_path = _write_config(
        tmp_path,
        [{"sequence": "lo", "description": "old", "action": "change_directory", "path": "/tmp/old"}],
    )
    controller, overlay = _controller(tmp_path, cwd="/tmp/new", config_path=config_path)
    controller.enter()
    for code in (ecodes.KEY_L, ecodes.KEY_O):
        controller.handle(_event(code), shift_down=set(), ctrl_down=False, caps_lock=False)
    rendered_existing = overlay.update.call_args[0][0]
    assert "/tmp/old" in rendered_existing

    controller.handle(
        _event(ecodes.KEY_BACKSPACE), shift_down=set(), ctrl_down=False, caps_lock=False
    )
    rendered_cleared = overlay.update.call_args[0][0]
    assert "/tmp/old" not in rendered_cleared


def test_enter_shows_existing_path_binding(tmp_path):
    """Opening the overlay for an already-bound path shows its current shorthand."""
    config_path = _write_config(
        tmp_path,
        [{"sequence": "abc", "description": "old", "action": "change_directory", "path": "/tmp/shared"}],
    )
    controller, overlay = _controller(tmp_path, cwd="/tmp/shared", config_path=config_path)
    controller.enter()

    rendered = overlay.update.call_args[0][0]
    assert "abc" in rendered
    assert "/tmp/shared" in rendered


def test_submit_path_already_bound_replaces(tmp_path):
    """Binding an already-bound path with a new shorthand replaces the old entry."""
    config_path = _write_config(
        tmp_path,
        [{"sequence": "abc", "description": "old", "action": "change_directory", "path": "/tmp/shared"}],
    )
    calls = []

    def bind_runner(sequence, path, config_path, replace=False):
        calls.append((sequence, path, config_path, replace))
        return 0

    controller, overlay = _controller(
        tmp_path,
        cwd="/tmp/shared",
        bind_runner=bind_runner,
        config_path=config_path,
    )
    controller.enter()
    for code in (ecodes.KEY_L, ecodes.KEY_O, ecodes.KEY_Q, ecodes.KEY_W):
        controller.handle(_event(code), shift_down=set(), ctrl_down=False, caps_lock=False)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=False, caps_lock=False)

    assert calls == [("loqw", "/tmp/shared", str(config_path), True)]
    assert controller.active is False
    overlay.hide.assert_called_once()


def test_escape_closes_without_saving(tmp_path):
    saved = []

    controller, overlay = _controller(
        tmp_path,
        bind_runner=lambda *args, **kwargs: saved.append(args) or 0,
    )
    controller.enter()
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), ctrl_down=False, caps_lock=False)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=False, caps_lock=False)

    assert saved == []
    assert controller.active is False
    overlay.hide.assert_called_once()