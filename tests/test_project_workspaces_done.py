"""Tests for test_project_workspaces: done scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



def test_done_cleanup_resolves_then_kills_then_closes_one_kitty_window():
    """Shared Done cleanup closes the session's Kitty OS window after kill.

    Window identity is captured while the tmux session is still resolvable
    (before kill). Only that one platform window id is closed.
    """
    events: list[tuple[str, object]] = []
    rows = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "launch_env": {
                "KBW_IN_PROGRESS_NOTE_ID": "note-live"
            },
        }
    ]

    def resolve_window(tmux_name: str) -> int:
        events.append(("resolve", tmux_name))
        assert tmux_name == "acc-codex-live"
        return 0xABCDEF

    def kill(tmux_name: str) -> bool:
        events.append(("kill", tmux_name))
        return True

    def close_window(window_id: int) -> bool:
        events.append(("close", window_id))
        return True

    def retile_after_close(window_id: int) -> bool:
        events.append(("retile", window_id))
        return True

    assert deactivate_session_by_note_id(
        "note-live",
        session_rows=rows,
        kill=kill,
        resolve_window=resolve_window,
        close_window=close_window,
        retile_after_close=retile_after_close,
    ) is True
    assert events == [
        ("resolve", "acc-codex-live"),
        ("retile", 0xABCDEF),
        ("kill", "acc-codex-live"),
        ("close", 0xABCDEF),
    ]




def test_done_cleanup_by_session_id_uses_same_resolve_kill_close_order():
    """Right-arrow notes path (session id) shares the same cleanup order."""
    events: list[tuple[str, object]] = []
    rows = [
        {
            "id": "session-42",
            "tmux_name": "acc-session-42",
        }
    ]

    assert deactivate_session_by_id(
        "session-42",
        session_rows=rows,
        kill=lambda name: events.append(("kill", name)) or True,
        resolve_window=lambda name: events.append(("resolve", name)) or 99,
        close_window=lambda wid: events.append(("close", wid)) or True,
        retile_after_close=lambda wid: events.append(("retile", wid)) or True,
    ) is True
    assert events == [
        ("resolve", "acc-session-42"),
        ("retile", 99),
        ("kill", "acc-session-42"),
        ("close", 99),
    ]




def test_done_cleanup_skips_close_when_window_unresolved():
    """Missing Kitty window must not fail Done; kill still runs, no close."""
    killed: list[str] = []
    closed: list[int] = []
    rows = [
        {
            "id": "session-orphan",
            "tmux_name": "acc-orphan",
            "launch_env": {
                "KBW_IN_PROGRESS_NOTE_ID": "note-orphan"
            },
        }
    ]

    assert deactivate_session_by_note_id(
        "note-orphan",
        session_rows=rows,
        kill=lambda name: killed.append(name) or True,
        resolve_window=lambda _name: 0,
        close_window=lambda wid: closed.append(wid) or True,
        retile_after_close=lambda wid: closed.append(("retile", wid)) or True,
    ) is True
    assert killed == ["acc-orphan"]
    assert closed == []




def test_done_cleanup_does_not_close_unrelated_window_ids():
    """Only the resolved id for this session is closed — never a sibling list."""
    closed: list[int] = []
    rows = [
        {
            "id": "session-a",
            "tmux_name": "acc-a",
            "launch_env": {
                "KBW_IN_PROGRESS_NOTE_ID": "note-a"
            },
        },
        {
            "id": "session-b",
            "tmux_name": "acc-b",
            "launch_env": {
                "KBW_IN_PROGRESS_NOTE_ID": "note-b"
            },
        },
    ]
    windows = {"acc-a": 111, "acc-b": 222}

    assert deactivate_session_by_note_id(
        "note-a",
        session_rows=rows,
        kill=lambda _name: True,
        resolve_window=lambda name: windows[name],
        close_window=lambda wid: closed.append(wid) or True,
        retile_after_close=lambda wid: closed.append(("retile", wid)) or True,
    ) is True
    assert closed == [("retile", 111), 111]
