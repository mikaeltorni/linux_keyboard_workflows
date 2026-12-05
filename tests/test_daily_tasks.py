"""Tests for the daily-task system: store flags, the right-side box, and the
compose/numpad/D-view controller wiring.

Daily tasks are ordinary active notes flagged ``daily``. A task counts as done
only until the next 6 AM local reset (computed at read time, no background job),
and done tasks stay in the box struck through rather than disappearing. The box
sits in its own overlay window to the right of the notes overlay and is shown
only while notes mode is open and at least one daily task is still undone.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.notes_mode import NotesModeController, _DAILY_NUMPAD_SLOTS
from src.notes.notes_store import NotesStore, daily_reset_boundary
from src.overlay.notes_display import (
    DONE_ROW_MARKER,
    format_daily_box,
    notes_overlay_markup,
)


# -- Store: daily flag, reset boundary, mark/read --------------------------

def test_add_and_read_daily_entries(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("water plants", daily=True)
    store.add("plain note")
    store.add("stand-up", daily=True)

    daily = store.read_daily_entries()
    assert {entry.text for entry in daily} == {"water plants", "stand-up"}
    assert all(entry.daily for entry in daily)


def test_daily_done_state_resets_at_six_am():
    now = datetime(2026, 7, 7, 9, 0, tzinfo=timezone.utc).astimezone()
    boundary = daily_reset_boundary(now)
    assert boundary.hour == 6 and boundary <= now

    # Marked after the boundary -> still done today.
    from src.notes.notes_store import NoteEntry

    fresh = NoteEntry(
        id="a", text="t", created_at=now.isoformat(), daily=True,
        daily_done_at=(boundary + timedelta(minutes=1)).isoformat(),
    )
    assert fresh.is_daily_done(now) is True

    # Marked before the boundary -> reset, counts as undone again.
    stale = NoteEntry(
        id="b", text="t", created_at=now.isoformat(), daily=True,
        daily_done_at=(boundary - timedelta(minutes=1)).isoformat(),
    )
    assert stale.is_daily_done(now) is False


def test_boundary_rolls_back_a_day_before_six_am():
    # 05:30 local (naive -> local) is before the 6 AM reset, so the boundary is
    # yesterday's 6 AM.
    before = datetime(2026, 7, 7, 5, 30).astimezone()
    boundary = daily_reset_boundary(before)
    assert boundary.hour == 6
    assert boundary.date() == (before - timedelta(days=1)).date()


def test_mark_daily_done_by_id_and_restore(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("gym", daily=True)
    entry = store.read_daily_entries()[0]

    store.mark_daily_done(entry.id, True)
    assert store.read_daily_entries()[0].is_daily_done() is True

    store.mark_daily_done(entry.id, False)
    assert store.read_daily_entries()[0].is_daily_done() is False
    assert store.read_daily_entries()[0].daily_done_at is None


def test_mark_daily_done_unknown_id_returns_none(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    assert store.mark_daily_done("missing", True) is None


def test_editing_note_off_daily_clears_done_state(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("gym", daily=True)
    entry = store.read_daily_entries()[0]
    store.mark_daily_done(entry.id, True)

    # Clearing the daily flag drops the recorded done timestamp too.
    updated = store.update_text_and_metadata_at(
        0, "gym", deadline=None, notify=True, priority=None, daily=False
    )
    assert updated.daily is False
    assert updated.daily_done_at is None


# -- Rendering: box text + strikethrough markup ----------------------------

def test_format_daily_box_numbers_and_strikes():
    box = format_daily_box([("water", False), ("gym", True), ("standup", False)])
    lines = box.split("\n")
    assert lines[0] == "★ daily"
    assert lines[1] == "1 water"
    assert lines[2] == DONE_ROW_MARKER + "2 gym"  # done -> struck marker
    assert lines[3] == "3 standup"
    # The DAILY word never leaks into the box.
    assert "DAILY" not in box


def test_done_row_renders_strikethrough_markup():
    box = format_daily_box([("gym", True)])
    _plain, markup = notes_overlay_markup(box)
    assert "<s>" in markup and "</s>" in markup


# -- Controller wiring -----------------------------------------------------

class RecordingOverlay:
    """Overlay double recording lifecycle and text calls in order."""

    def __init__(self):
        self.calls = []
        self.visible = False

    def show(self, initial_text="", centered=False):
        self.visible = True
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.visible = True
        self.calls.append(("update", text))

    def hide(self):
        self.visible = False
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("set_color", color))

    def set_position(self, position):
        self.calls.append(("set_position", position))

    def last_update(self):
        for call in reversed(self.calls):
            if call[0] == "update":
                return call[1]
        return None


def _event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def _controller(tmp_path, notes=(), daily=()):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    for note in daily:
        store.add(note, daily=True)
    done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = {ecodes.KEY_A: "a", ecodes.KEY_B: "b"}.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    daily_overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        done_store=done_store,
        daily_overlay=daily_overlay,
    )
    return controller, overlay, daily_overlay, store


def test_box_shown_on_open_when_undone_daily_tasks_exist(tmp_path):
    controller, _overlay, box, _store = _controller(tmp_path, daily=["water", "gym"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert box.visible is True
    assert box.last_update().startswith("★ daily")
    assert "1 " in box.last_update()


def test_box_hidden_when_no_daily_tasks(tmp_path):
    controller, _overlay, box, _store = _controller(tmp_path, notes=["plain"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert box.visible is False


def test_box_hidden_when_all_daily_tasks_done(tmp_path):
    controller, _overlay, box, store = _controller(tmp_path, daily=["gym"])
    store.mark_daily_done(store.read_daily_entries()[0].id, True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert box.visible is False


def test_numpad_marks_daily_task_done_regardless_of_numlock(tmp_path):
    controller, _overlay, box, store = _controller(tmp_path, daily=["water", "gym"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Numpad 1 (KEY_KP1) marks the first daily task done. These evdev keypad
    # codes arrive whether or not NumLock is on.
    first_text = controller._daily_entries[0].text
    decision = controller.handle(_event(ecodes.KEY_KP1), shift_down=set())
    assert decision == (False, None, None)
    done_texts = [e.text for e in store.read_daily_entries() if e.is_daily_done()]
    assert first_text in done_texts


def test_numpad_toggles_done_off_on_second_press(tmp_path):
    # Two tasks so the box stays visible (one still undone) after marking the
    # first, keeping the numpad slots live for the toggle-off press.
    controller, _overlay, box, store = _controller(tmp_path, daily=["water", "gym"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    first_id = controller._daily_entries[0].id
    controller.handle(_event(ecodes.KEY_KP1), shift_down=set())
    done_after_first = {e.id for e in store.read_daily_entries() if e.is_daily_done()}
    assert first_id in done_after_first
    controller.handle(_event(ecodes.KEY_KP1), shift_down=set())
    done_after_second = {e.id for e in store.read_daily_entries() if e.is_daily_done()}
    assert first_id not in done_after_second


def test_numpad_out_of_range_slot_is_swallowed(tmp_path):
    controller, _overlay, box, store = _controller(tmp_path, daily=["only"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # KEY_KP5 -> slot 4, no such task; must be swallowed, nothing marked.
    decision = controller.handle(_event(ecodes.KEY_KP5), shift_down=set())
    assert decision == (False, None, None)
    assert store.read_daily_entries()[0].is_daily_done() is False


def test_ctrl_d_flags_compose_note_daily_with_badge(tmp_path):
    controller, overlay, _box, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)  # compose
    # The daily flag moved from bare Ctrl+D to Ctrl+Shift+D (Ctrl+D now
    # duplicates in the browse list); press Ctrl+Shift+D to flag the draft.
    controller.handle(
        _event(ecodes.KEY_D), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert "[DAILY]" in overlay.last_update()
    # Type "ab" and save.
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_daily_entries()[0].text == "ab"


def test_ctrl_d_toggles_off(tmp_path):
    controller, overlay, _box, _store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    controller.handle(
        _event(ecodes.KEY_D), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert "[DAILY]" in overlay.last_update()
    controller.handle(
        _event(ecodes.KEY_D), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert "[DAILY]" not in overlay.last_update()


def test_daily_tasks_hidden_from_active_menu(tmp_path):
    controller, overlay, _box, _store = _controller(
        tmp_path, notes=["plain"], daily=["gym"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.list_kind == "active"
    rendered = overlay.last_update()
    assert "plain" in rendered
    assert "gym" not in rendered  # daily tasks only surface under D
    # The D drill-in is documented on the F1 help screen, not the compact hint.
    from src.hotkey.notes_help import HELP_SECTIONS

    documented = {
        (hotkey.keys, hotkey.action)
        for section in HELP_SECTIONS
        for hotkey in section.entries
    }
    assert ("D", "daily-tasks view") in documented


def test_d_opens_daily_edit_view(tmp_path):
    controller, overlay, _box, _store = _controller(tmp_path, notes=["plain"], daily=["gym"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_D), shift_down=set())
    assert controller.list_kind == "daily"
    assert "★ daily" in overlay.last_update()
    assert "gym" in overlay.last_update()
    assert "plain" not in overlay.last_update()  # filtered to daily tasks


def test_d_from_daily_view_returns_to_active(tmp_path):
    controller, overlay, _box, _store = _controller(tmp_path, notes=["plain"], daily=["gym"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_D), shift_down=set())
    controller.handle(_event(ecodes.KEY_D), shift_down=set())
    assert controller.list_kind == "active"


def test_reset_hides_daily_box(tmp_path):
    controller, _overlay, box, _store = _controller(tmp_path, daily=["gym"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert box.visible is True
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert box.visible is False


def test_daily_overlay_none_is_safe(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("gym", daily=True)
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=overlay,
        daily_overlay=None,
    )
    # Opening and marking must not raise when the box overlay is disabled.
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_KP1), shift_down=set())
