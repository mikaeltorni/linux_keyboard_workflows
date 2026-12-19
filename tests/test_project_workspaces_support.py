"""Shared helpers for tests/test_project_workspaces_*.py (split from tests/test_project_workspaces.py)."""
from __future__ import annotations



import subprocess


from pathlib import Path


from unittest.mock import MagicMock, patch



from evdev import ecodes



from src.hotkey.modifier_tracker import ModifierTracker


from src.hotkey.notes_agent_launch import (
    SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV,
)


from src.hotkey.notes_mode import _default_agent_launcher


from src.notes.notes_store import NotesStore


from src.notes.primary_monitor import (
    PRIMARY_MONITOR_ENV,
    refresh_primary_monitor,
    reset_primary_monitor_cache,
    resolve_primary_monitor,
)


from src.overlay.notes_display import RED_FG_END, RED_FG_MARKER


from src.notes.workspace_runtime import (
    PHRASE_AUTOMATION_MONITOR_ENV,
    PHRASE_AUTOMATION_TILE_ENV,
    PHRASE_AUTOMATION_WORKSPACE_ENV,
    WORKSPACE_WINDOW_TITLE_ENV,
    build_workspace_launch_env,
    claim_startup_open_for_boot,
    close_tmux_attached_window,
    close_platform_window,
    deactivate_session_by_id,
    deactivate_session_by_note_id,
    monitor_label,
    move_window_to_workspace,
    open_live_in_progress_sessions,
    place_window_in_workspace,
    resolve_tmux_kitty_platform_window_id,
    switch_to_workspace,
    tile_label,
    workspace_label,
)


from tests.test_notes_mode import _controller, _event




def _project_note_controller(tmp_path, *, in_progress=False):
    controller, overlay, store = _controller(
        tmp_path,
        notes=() if in_progress else ["ship it"],
        in_progress=["ship it"] if in_progress else (),
    )
    project = store.add_project("web", (10, 20, 30))
    assert project is not None
    target_store = controller.in_progress_store if in_progress else store
    assert target_store is not None
    target_store.set_project_at(0, project.id)
    return controller, overlay, store, project, target_store




class _FakeDesktop:
    """Simulate xdotool window search/move/query against mutable X state.

    ``windows`` maps window id -> 0-based desktop. ``scans`` is a queue of
    window-id lists returned by successive ``search --pid`` calls (the last
    entry repeats once the queue empties), letting tests replay the real-world
    race where an early transient window id is replaced by the final one.
    """

    def __init__(self, windows: dict[str, int], scans: list[list[str]]):
        self.windows = dict(windows)
        self.scans = list(scans)
        self.calls: list[list[str]] = []
        self.sleeps: list[float] = []

    def run(self, command, **_kwargs):
        self.calls.append(command)
        action = command[1]
        if action == "search":
            ids = self.scans.pop(0) if len(self.scans) > 1 else self.scans[0]
            return MagicMock(returncode=0, stdout="".join(f"{w}\n" for w in ids))
        if action == "set_desktop_for_window":
            window_id, desktop = command[2], int(command[3])
            if window_id not in self.windows:
                return MagicMock(returncode=1, stdout="")
            self.windows[window_id] = desktop
            return MagicMock(returncode=0, stdout="")
        if action == "get_desktop_for_window":
            window_id = command[2]
            if window_id not in self.windows:
                return MagicMock(returncode=1, stdout="")
            return MagicMock(returncode=0, stdout=f"{self.windows[window_id]}\n")
        raise AssertionError(f"unexpected xdotool call: {command}")

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)




_XDOTOOL = lambda name: "/usr/bin/xdotool" if name == "xdotool" else None  # noqa: E731
