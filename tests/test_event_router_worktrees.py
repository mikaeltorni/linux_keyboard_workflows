"""§tw must keep the Phrase overlay open with the ACC worktree list."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from evdev import ecodes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.event_router import (  # noqa: E402
    EventRouter,
    fetch_acc_worktree_list,
)
from src.hotkey_binding import HotkeyBinding  # noqa: E402


class RecordingOverlay:
    """Overlay double recording show/update/hide calls."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("set_color", color))

    def shutdown(self):
        self.calls.append(("shutdown",))


SECTION = ecodes.KEY_GRAVE
CHAR_MAP = {
    ecodes.KEY_T: "t",
    ecodes.KEY_W: "w",
    ecodes.KEY_N: "n",
}


def _event(code, value):
    ev = MagicMock()
    ev.type = ecodes.EV_KEY
    ev.code = code
    ev.value = value
    return ev


def _make_router(overlay, bindings):
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: CHAR_MAP.get(code)
    return EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=bindings,
        translator=translator,
        overlay=overlay,
    )


def test_fetch_acc_worktree_list_uses_stdout():
    runner = MagicMock(
        return_value=SimpleNamespace(returncode=0, stdout="repo  wt  /path\n", stderr="")
    )
    with patch("src.hotkey.event_router.Path.is_file", return_value=True):
        text = fetch_acc_worktree_list(runner=runner)
    assert "repo  wt  /path" in text
    argv = runner.call_args[0][0]
    assert argv[-2:] == ["sessions", "worktrees"]
    assert "--gui" not in argv
    assert "--all" not in argv


def test_fetch_acc_worktree_list_forwards_focused_title():
    runner = MagicMock(
        return_value=SimpleNamespace(returncode=0, stdout="repo  wt  /path\n", stderr="")
    )
    with patch("src.hotkey.event_router.Path.is_file", return_value=True):
        fetch_acc_worktree_list(runner=runner, title="Focused agent - three trees")
    argv = runner.call_args[0][0]
    assert "--title" in argv
    assert "Focused agent - three trees" in argv


def test_tw_keeps_overlay_open_with_list():
    overlay = RecordingOverlay()
    binding = HotkeyBinding(
        sequence="tw",
        action="show_worktrees",
        description="Show ACC linked worktrees",
        command="acc-session-worktrees",
    )
    router = _make_router(overlay, [binding])
    listing = "installation_scripts  actual_worktree  /wt"
    with patch("src.hotkey.event_router.fetch_acc_worktree_list", return_value=listing) as fetch:
        router._kitty_title_provider = lambda: "Focused agent - three trees"
        router.route(_event(SECTION, 1))
        router.route(_event(ecodes.KEY_T, 1))
        forward, matched, flush = router.route(_event(ecodes.KEY_W, 1))
    fetch.assert_called_once_with(title="Focused agent - three trees")
    assert forward is False and matched is None and flush is None
    assert ("hide",) not in overlay.calls
    assert any(
        call[0] == "update" and "installation_scripts" in call[1]
        for call in overlay.calls
    )


def test_legacy_launch_command_tw_still_opens_overlay():
    overlay = RecordingOverlay()
    binding = HotkeyBinding(
        sequence="tw",
        action="launch_command",
        description="Show ACC linked worktrees",
        command="acc-session-worktrees",
    )
    router = _make_router(overlay, [binding])
    with patch("src.hotkey.event_router.fetch_acc_worktree_list", return_value="repo  wt"):
        router.route(_event(SECTION, 1))
        router.route(_event(ecodes.KEY_T, 1))
        forward, matched, flush = router.route(_event(ecodes.KEY_W, 1))
    assert forward is False and matched is None
    assert any(call[0] == "update" and "repo  wt" in call[1] for call in overlay.calls)
