"""Public checks that session close schedules background Super+T retiling."""

from __future__ import annotations

import pytest

from src.notes.workspace_runtime import deactivate_session_by_id, deactivate_session_by_note_id


def _close_rows():
    """Build one linked session row shared by the note-id and session-id paths.

    Parameters: none.
    Returns: tuple of registry rows for the isolated close scenario.
    """
    print("parameters=none")
    rows = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "launch_env": {"KBW_IN_PROGRESS_NOTE_ID": "note-live"},
        }
    ]
    print(rows)
    return rows


@pytest.mark.parametrize("trigger", ["note", "session"])
def test_close_paths_schedule_retile_before_kill_and_window_close(trigger):
    """Schedule close retiling with the resolved XID before killing tmux and closing Kitty.

    Parameters: trigger - note-id F4 completion path or session-id taskbar completion path.
    Returns: None.
    """
    print(f"trigger={trigger}")
    events: list[tuple[str, object]] = []
    rows = _close_rows()

    def resolve_window(tmux_name: str) -> int:
        """Record the window resolution before tmux teardown.

        Parameters: tmux_name - live tmux session name.
        Returns: resolved X11 window identifier.
        """
        print(f"tmux_name={tmux_name}")
        events.append(("resolve", tmux_name))
        print(0xABCDEF)
        return 0xABCDEF

    def retile_after_close(window_id: int) -> bool:
        """Record the D-Bus retiling request captured while the window is alive.

        Parameters: window_id - resolved X11 window identifier.
        Returns: True when the request was accepted.
        """
        print(f"window_id={window_id}")
        events.append(("retile", window_id))
        print(True)
        return True

    def kill(tmux_name: str) -> bool:
        """Record tmux session termination after retiling is scheduled.

        Parameters: tmux_name - live tmux session name.
        Returns: True when the session was stopped.
        """
        print(f"tmux_name={tmux_name}")
        events.append(("kill", tmux_name))
        print(True)
        return True

    def close_window(window_id: int) -> bool:
        """Record the single Kitty window close after tmux teardown.

        Parameters: window_id - resolved X11 window identifier.
        Returns: True when the close request was accepted.
        """
        print(f"window_id={window_id}")
        events.append(("close", window_id))
        print(True)
        return True

    if trigger == "note":
        result = deactivate_session_by_note_id(
            "note-live", session_rows=rows, kill=kill,
            resolve_window=resolve_window, close_window=close_window,
            retile_after_close=retile_after_close,
        )
    else:
        result = deactivate_session_by_id(
            "session-live", session_rows=rows, kill=kill,
            resolve_window=resolve_window, close_window=close_window,
            retile_after_close=retile_after_close,
        )
    assert result is True
    assert events == [
        ("resolve", "acc-codex-live"),
        ("retile", 0xABCDEF),
        ("kill", "acc-codex-live"),
        ("close", 0xABCDEF),
    ]
    print(None)


def test_retile_failure_does_not_block_kill_or_window_close():
    """Keep closing the session when the optional retiling D-Bus request raises.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events: list[tuple[str, object]] = []
    rows = _close_rows()

    def retile_after_close(window_id: int) -> bool:
        """Raise as if gdbus failed after resolution.

        Parameters: window_id - resolved X11 window identifier.
        Returns: never returns normally.
        """
        print(f"window_id={window_id}")
        events.append(("retile", window_id))
        raise OSError("gdbus unavailable")

    def kill(tmux_name: str) -> bool:
        """Record tmux termination after the retile error.

        Parameters: tmux_name - live tmux session name.
        Returns: True when the session was stopped.
        """
        print(f"tmux_name={tmux_name}")
        events.append(("kill", tmux_name))
        print(True)
        return True

    def close_window(window_id: int) -> bool:
        """Record window close after the retile error.

        Parameters: window_id - resolved X11 window identifier.
        Returns: True when the close request was accepted.
        """
        print(f"window_id={window_id}")
        events.append(("close", window_id))
        print(True)
        return True

    result = deactivate_session_by_note_id(
        "note-live", session_rows=rows,
        resolve_window=lambda _name: 0xABCDEF,
        kill=kill, close_window=close_window,
        retile_after_close=retile_after_close,
    )
    assert result is True
    assert events == [
        ("retile", 0xABCDEF),
        ("kill", "acc-codex-live"),
        ("close", 0xABCDEF),
    ]
    print(None)


def test_unresolved_window_skips_close_retiling():
    """Do not request retiling when no platform window was resolved.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events: list[tuple[str, object]] = []
    rows = _close_rows()

    def retile_after_close(window_id: int) -> bool:
        """Record an unexpected retiling request.

        Parameters: window_id - resolved X11 window identifier.
        Returns: True.
        """
        print(f"window_id={window_id}")
        events.append(("retile", window_id))
        print(True)
        return True

    result = deactivate_session_by_note_id(
        "note-live", session_rows=rows,
        resolve_window=lambda _name: 0,
        kill=lambda name: events.append(("kill", name)) or True,
        close_window=lambda wid: events.append(("close", wid)) or True,
        retile_after_close=retile_after_close,
    )
    assert result is True
    assert events == [("kill", "acc-codex-live")]
    print(None)
