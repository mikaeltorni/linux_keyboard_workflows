"""Shared helpers for tests/test_event_router_notes_*.py (split from tests/test_event_router_notes.py)."""



from unittest.mock import MagicMock


import pytest


from datetime import datetime, timedelta, timezone


import json


import subprocess


import threading



from evdev import InputEvent, ecodes



import src.hotkey.event_router as event_router


from src.code_review.controller import CodeReviewController


from src.hotkey.event_router import EventRouter, _format_history_timestamp


from src.hotkey.focused_transfer_launcher import FocusedPromptHistoryLauncher


from src.hotkey.notes_mode import BRAIN_DUMP_OVERLAY_COLOR, TODO_QUICK_OVERLAY_COLOR


from src.hotkey.sequence_tracker import HotkeySequenceTracker


from src.hotkey_binding import HotkeyBinding


from src.interceptor import HotkeyInterceptor


from src.notes.document_lock import document_lock


from src.notes.notes_store import NotesStore


from src.overlay.notes_display import (
    HISTORY_FINISH_ROW_MARKER,
    HISTORY_FINISH_TEXT_COLOR,
    HISTORY_TIMESTAMP_FG_MARKER,
    HISTORY_TIMESTAMP_FG_END,
    HISTORY_TIMESTAMP_TEXT_COLOR,
    HISTORY_USER_ROW_MARKER,
    PROMPT_HISTORY_COUNTER_ROW_MARKER,
    format_notes_overlay_text,
    notes_overlay_markup,
    split_history_timestamp_suffix,
)



SECTION = ecodes.KEY_GRAVE


CHAR_MAP = {
    ecodes.KEY_K: "k",
    ecodes.KEY_H: "h",
    ecodes.KEY_I: "i",
}




class _RecordingOverlay:
    """Minimal overlay double for router-level color/text assertions."""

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

    def set_center_at(self, x, y):
        self.calls.append(("set_center_at", x, y))

    def last_update(self):
        for call in reversed(self.calls):
            if call[0] == "update":
                return call[1]
        return None




def _router_with_chars(tmp_path, char_map, notes=(), bindings=None):
    """Build a router whose translator maps the given keycode->char map."""
    router, store = _router(tmp_path, notes=notes, bindings=bindings)
    router.translator.keycode_to_char.side_effect = char_map.get
    router.translator.keycode_to_shifted_char.side_effect = lambda code: None
    return router, store




def _event(code, value):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event




def _wheel_event(value):
    event = MagicMock()
    event.type = ecodes.EV_REL
    event.code = ecodes.REL_WHEEL
    event.value = value
    return event




def _button_event(code, value):
    """A mouse button press/release (BTN_* range, EV_KEY type)."""
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event




def _router(
    tmp_path,
    notes=(),
    history=(),
    done=(),
    with_done_store=True,
    bindings=None,
    overlay=None,
):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    history_store = NotesStore(path=path, collection="used_notes", max_entries=200)
    for note in history:
        history_store.add(note)
    done_store = None
    if with_done_store:
        done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
        for note in done:
            done_store.add(note)
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: CHAR_MAP.get(code)
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=bindings or [],
        translator=translator,
        overlay=overlay,
        notes_store=store,
        notes_in_progress_store=in_progress_store,
        notes_history_store=history_store,
        notes_done_store=done_store,
        codex_tmux_provider=lambda: "",
    )
    # The real FocusProbe may report "no editable field focused" in the test
    # environment, which would block pastes; these tests exercise routing, not
    # the guard, so neutralize it here (guard behavior is covered in
    # tests/test_notes_mode.py).
    router._notes.focus_probe = None
    return router, store




def _tag_note_with_repo_project(store, text, repo_path):
    """Tag the note whose text is ``text`` with a project pointing at a repo.

    The send flow's repo gate only promotes notes that resolve to a real
    project path, so tests that want the promotion path must set one up.

    Args:
        store: The ``current_notes`` store holding the note.
        text: Exact note text to tag.
        repo_path: Filesystem path stored on the project.

    Returns:
        The stable id of the tagged note.
    """
    project = store.add_project("proj", (10, 20, 30))
    store.set_project_path(project.id, str(repo_path))
    entry = next(item for item in store.read_entries_sorted() if item.text == text)
    store.set_project_by_id(entry.id, project.id)
    return entry.id
