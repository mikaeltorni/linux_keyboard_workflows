"""Tests for the background mapping from focused Kitty windows to note ids."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from src.agent_monitor.focused_note import FocusedNoteTracker
from src.notes.kitty_outline import PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV


def test_tracker_caches_the_focused_note_and_clears_it_for_non_kitty_windows():
    active_window = {"id": 0x460000B}
    calls = []

    def run(argv, **_kwargs):
        calls.append(tuple(argv))
        if argv[:2] == ["xprop", "-root"]:
            return SimpleNamespace(
                stdout=(
                    f"_NET_ACTIVE_WINDOW(WINDOW): window id # 0x{active_window['id']:x}\n"
                )
            )
        classes = (
            '"kitty", "kitty"'
            if active_window["id"] == 0x460000B
            else '"firefox", "firefox"'
        )
        return SimpleNamespace(
            stdout=(
                f"WM_CLASS(STRING) = {classes}\n"
                '_NET_WM_NAME(UTF8_STRING) = "focused window"\n'
                "_NET_WM_PID(CARDINAL) = 1234\n"
            )
        )

    changed = []
    tracker = FocusedNoteTracker(
        run=run,
        environ_for=lambda pid: (
            {PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: "note-1"}
            if pid == 1234 and active_window["id"] == 0x460000B
            else {}
        ),
        on_change=lambda: changed.append(True),
        logger=MagicMock(),
    )

    assert tracker.poll_once() is True
    assert tracker.get_note_id() == "note-1"
    assert tracker.poll_once() is False
    assert len(calls) == 3  # root probe only while the same window stays focused
    assert tracker.get_note_id() == "note-1"

    active_window["id"] = 0x123
    assert tracker.poll_once() is True
    assert tracker.get_note_id() is None
    assert changed == [True, True]


def test_cached_note_lookup_does_not_probe_the_desktop():
    run = MagicMock()
    tracker = FocusedNoteTracker(run=run, logger=MagicMock())

    assert tracker.get_note_id() is None
    run.assert_not_called()
