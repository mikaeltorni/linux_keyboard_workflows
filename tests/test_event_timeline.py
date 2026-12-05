"""Tests for the rolling event timeline: store window queries, top-box rendering,
and notes-mode controller wiring (including past/next window cycle hotkeys).

An *event* is an active note carrying an ``event_date``; a *deadline* is a due
note carrying no event date. The timeline is a rolling window measured from
*now* (not a calendar day): default open shows next 24 hours; ``Q`` / ``W`` step
past/next horizons in 24h increments (adjacent top-row letters). Events (``●``)
and deadlines (``◆``) in the active window are pinned atop the notes overlay;
the default empty next-24h frame is omitted until the user cycles or items exist.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.notes_mode import NotesModeController
from src.notes.notes_store import NotesStore
from src.overlay.notes_display import (
    TIMELINE_EVENT_MARKER,
    TIMELINE_DEADLINE_MARKER,
    TIMELINE_PAYLOAD_MARKER,
    TimelineItem,
    format_event_timeline,
    format_notes_overlay_text,
    timeline_line_count,
    timeline_payload,
)


def _event(start_hours, clock, text, *, end_hours=None, end_label=None):
    """Build an event TimelineItem for rendering tests."""
    return TimelineItem(
        kind="event",
        start_hours=start_hours,
        end_hours=end_hours,
        start_label=clock,
        end_label=end_label,
        text=text,
    )


def _deadline(start_hours, clock, text):
    """Build a deadline TimelineItem for rendering tests."""
    return TimelineItem(
        kind="deadline",
        start_hours=start_hours,
        end_hours=None,
        start_label=clock,
        end_label=None,
        text=text,
    )


# -- Store: rolling 24h window --------------------------------------------

def test_read_upcoming_events_windows_next_24h(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("in two hours", event_date=now + timedelta(hours=2))
    store.add("in twenty hours", event_date=now + timedelta(hours=20))
    store.add("in two days", event_date=now + timedelta(days=2))
    store.add("an hour ago", event_date=now - timedelta(hours=1))
    store.add("plain todo")  # no event_date at all

    upcoming = store.read_upcoming_events(now)

    assert [e.text for e in upcoming] == ["in two hours", "in twenty hours"]


def test_read_upcoming_events_includes_boundaries(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("right now", event_date=now)
    store.add("exactly 24h", event_date=now + timedelta(hours=24))
    store.add("just over 24h", event_date=now + timedelta(hours=24, minutes=1))

    upcoming = store.read_upcoming_events(now)

    assert [e.text for e in upcoming] == ["right now", "exactly 24h"]


def test_read_upcoming_events_sorted_soonest_first(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("later", event_date=now + timedelta(hours=10))
    store.add("sooner", event_date=now + timedelta(hours=3))

    upcoming = store.read_upcoming_events(now)

    assert [e.text for e in upcoming] == ["sooner", "later"]


def test_read_upcoming_deadlines_windows_and_excludes_events(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("due soon", deadline=now + timedelta(hours=4))
    store.add("due later today", deadline=now + timedelta(hours=20))
    store.add("due next week", deadline=now + timedelta(days=7))
    store.add("overdue", deadline=now - timedelta(hours=1))
    store.add("an event", event_date=now + timedelta(hours=2))  # not a deadline
    store.add("plain todo")

    upcoming = store.read_upcoming_deadlines(now)

    assert [e.text for e in upcoming] == ["due soon", "due later today"]


def test_read_upcoming_deadlines_sorted_and_bounded(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("later", deadline=now + timedelta(hours=10))
    store.add("sooner", deadline=now + timedelta(hours=2))
    store.add("exactly 24h", deadline=now + timedelta(hours=24))
    store.add("just over", deadline=now + timedelta(hours=24, minutes=1))

    upcoming = store.read_upcoming_deadlines(now)

    assert [e.text for e in upcoming] == ["sooner", "later", "exactly 24h"]


# -- Store: event end times ------------------------------------------------

def test_add_event_with_end_stores_span(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add(
        "meeting",
        event_date=now + timedelta(hours=2),
        event_end=now + timedelta(hours=3),
    )
    entry = store.read_events()[0]
    assert entry.event_date_datetime() == now + timedelta(hours=2)
    assert entry.event_end_datetime() == now + timedelta(hours=3)


def test_event_end_dropped_without_event_date(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("no date", event_end=now + timedelta(hours=3))
    entry = store.read_entries_sorted()[0]
    assert entry.event_end is None


def test_update_event_end_at_sets_and_clears(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("event", event_date=now + timedelta(hours=2))
    store.update_event_end_at(0, now + timedelta(hours=4))
    assert store.read_events()[0].event_end_datetime() == now + timedelta(hours=4)
    store.update_event_end_at(0, None)
    assert store.read_events()[0].event_end is None


def test_clearing_event_date_clears_end(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add(
        "event",
        event_date=now + timedelta(hours=2),
        event_end=now + timedelta(hours=3),
    )
    store.update_event_date_at(0, None)
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is None and entry.event_end is None


# -- Rendering: the framed calendar box ------------------------------------

WIDTH = 100  # fixed render width for deterministic layout assertions


def test_format_event_timeline_empty_is_blank():
    assert format_event_timeline([], WIDTH) == ""


def test_format_event_timeline_is_a_full_width_frame():
    box = format_event_timeline([_event(2.0, "14:00", "Dentist")], WIDTH)
    lines = box.split("\n")
    # Every row is the same full width — a clean rectangular box.
    assert all(len(line) == WIDTH for line in lines)
    # Top border carries the heading and the summary; bottom border closes it.
    assert lines[0].startswith("┌") and "Next 24 hours" in lines[0]
    assert "1 event" in lines[0]
    assert lines[-1].startswith("└") and lines[-1].endswith("┘")
    # Interior rows are wrapped by the vertical frame.
    for line in lines[1:-1]:
        assert line[0] == "│" or line[0] == "├"
        assert line[-1] == "│" or line[-1] == "┤"


def test_format_event_timeline_has_hour_ruler():
    box = format_event_timeline([_event(2.0, "14:00", "Dentist")], WIDTH)
    labels, ruler = box.split("\n")[1], box.split("\n")[2]
    # Hour labels: 0 near the left, 24 near the right, 12 present.
    assert labels.lstrip("│").lstrip().startswith("0")
    assert "24" in labels and "12" in labels
    # Ruler is a framed divider with hourly ┬ ticks.
    assert ruler[0] == "├" and ruler[-1] == "┤"
    assert "┬" in ruler


def test_format_event_timeline_event_box_holds_time_and_title():
    box = format_event_timeline(
        [_event(2.0, "14:00", "Meeting", end_hours=3.5, end_label="15:30")], WIDTH
    )
    # The event's box top border carries "● 14:00–15:30"; its body the title.
    assert f"{TIMELINE_EVENT_MARKER} 14:00–15:30" in box
    body = next(line for line in box.split("\n") if "Meeting" in line)
    assert body.strip("│ ").startswith("Meeting")
    # A real box: matching top/bottom corners appear.
    assert "┌─" in box and "─┐" in box and "└─" in box and "─┘" in box


def test_format_event_timeline_deadline_box():
    box = format_event_timeline([_deadline(6.0, "18:00", "Report due")], WIDTH)
    assert f"{TIMELINE_DEADLINE_MARKER} 18:00" in box
    assert "1 deadline" in box.split("\n")[0]
    assert any("Report due" in line for line in box.split("\n"))


def test_format_event_timeline_places_boxes_by_time():
    box = format_event_timeline(
        [_event(2.0, "14:00", "early"), _event(20.0, "08:00", "late")], WIDTH
    )
    lines = box.split("\n")
    # One lane per item: the 2h-out box starts left of the 20h-out box.
    early_left = lines[3].index("┌")
    late_left = lines[6].index("┌")
    assert early_left < late_left


def test_timeline_payload_round_trips_and_sizes():
    items = [
        _event(2.0, "14:00", "Meeting", end_hours=3.5, end_label="15:30"),
        _deadline(6.0, "18:00", "Report due"),
    ]
    payload = timeline_payload(items)
    # One compact line on the wire, expanded by the helper into the full box.
    assert payload.count("\n") == 0
    assert payload.startswith(TIMELINE_PAYLOAD_MARKER)
    rendered = format_notes_overlay_text(payload, WIDTH)
    lines = rendered.split("\n")
    # Height matches what the controller reserved for this item count.
    assert len(lines) == timeline_line_count(len(items))
    assert all(len(line) == WIDTH for line in lines)
    assert "14:00–15:30" in rendered and "Report due" in rendered


def test_timeline_payload_empty_for_no_items():
    assert timeline_payload([]) == ""


def test_format_event_timeline_caps_lanes_with_overflow_note():
    # Many simultaneous items (all at ~hour 2) force stacking beyond the cap.
    items = [_event(2.0, "14:00", f"e{i}") for i in range(20)]
    box = format_event_timeline(items, WIDTH)
    lines = box.split("\n")
    overflow = next(line for line in lines if "more not shown" in line)
    assert "+" in overflow and overflow[0] == "│" and overflow[-1] == "│"
    # No more than the lane cap worth of box tops are drawn (excluding the
    # frame's own top-left corner on line 0).
    assert sum(line.count("┌") for line in lines[1:]) <= 6


def test_format_event_timeline_floors_width():
    # A tiny width still renders a legible framed box rather than crashing.
    box = format_event_timeline([_deadline(3.0, "15:00", "Ship it")], 5)
    lines = box.split("\n")
    assert lines[0].startswith("┌") and lines[-1].startswith("└")
    assert all(len(line) == len(lines[0]) for line in lines)
    assert len(lines[0]) >= 44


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


def _controller(tmp_path, events=(), deadlines=()):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    now = datetime.now().astimezone()
    for text, offset in events:
        if offset is None:
            store.add(text)
        else:
            store.add(text, event_date=now + offset)
    for text, offset in deadlines:
        store.add(text, deadline=now + offset)
    done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = {}.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        done_store=done_store,
    )
    return controller, overlay, store


def test_timeline_payload_leads_overlay_and_expands_to_a_box(tmp_path):
    # The controller ships the calendar as a one-line payload pinned at the very
    # top of the browse text; the overlay helper expands it to the framed box at
    # the window's real monospace width.
    controller, overlay, _store = _controller(
        tmp_path, events=[("dentist", timedelta(hours=3))]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    body = overlay.last_update()
    assert body.startswith(TIMELINE_PAYLOAD_MARKER)
    rendered = format_notes_overlay_text(body, 100)
    assert rendered.startswith("┌") and "Next 24 hours" in rendered
    assert "dentist" in rendered


def test_timeline_payload_carries_deadlines(tmp_path):
    controller, overlay, _store = _controller(
        tmp_path, deadlines=[("ship the release", timedelta(hours=5))]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert rendered.startswith("┌") and "Next 24 hours" in rendered
    assert "1 deadline" in rendered
    assert "ship the release" in rendered


def test_no_timeline_when_no_events(tmp_path):
    controller, overlay, _store = _controller(tmp_path, events=[("plain", None)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "Next 24 hours" not in overlay.last_update()


def test_no_timeline_when_only_far_future_event(tmp_path):
    controller, overlay, _store = _controller(
        tmp_path, events=[("next week", timedelta(days=7))]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "Next 24 hours" not in overlay.last_update()


def test_timeline_reserves_rows_from_viewport(tmp_path, monkeypatch):
    # With the timeline pinned on top, its lines are reserved out of the row
    # budget so the total render still fits the monitor.
    monkeypatch.setenv("PHRASE_AUTOMATION_LIST_ROWS", "20")
    controller, _overlay, store = _controller(
        tmp_path,
        events=[("dentist", timedelta(hours=3)), ("deploy", timedelta(hours=9))],
    )
    for i in range(50):
        store.add(f"todo {i}")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    tl = controller._event_timeline_line_count()
    # The reserved height is the box's real rendered height, not the payload's
    # single line: frame(3) + one 3-row lane per item + bottom border.
    assert tl == 3 + 2 * 3 + 1
    rendered = format_notes_overlay_text(controller._event_timeline_text, 100)
    assert len(rendered.split("\n")) == tl
    start, end = controller._viewport()
    assert end - start <= controller._max_visible_rows - tl


def test_timeline_cache_cleared_on_close(tmp_path):
    controller, _overlay, _store = _controller(
        tmp_path, events=[("dentist", timedelta(hours=3))]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._event_timeline_text.startswith(TIMELINE_PAYLOAD_MARKER)
    assert controller._event_timeline_items == 1
    controller.reset(force=True)
    assert controller._event_timeline_text == ""
    assert controller._event_timeline_items == 0


# -- Store: past windows and multi-day next --------------------------------

def test_read_upcoming_events_within_48h(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("in 20h", event_date=now + timedelta(hours=20))
    store.add("in 36h", event_date=now + timedelta(hours=36))
    store.add("in 60h", event_date=now + timedelta(hours=60))

    within_24 = store.read_upcoming_events(now, within=timedelta(hours=24))
    within_48 = store.read_upcoming_events(now, within=timedelta(hours=48))

    assert [e.text for e in within_24] == ["in 20h"]
    assert [e.text for e in within_48] == ["in 20h", "in 36h"]


def test_read_past_events_windows_24h_and_48h(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("2h ago", event_date=now - timedelta(hours=2))
    store.add("20h ago", event_date=now - timedelta(hours=20))
    store.add("36h ago", event_date=now - timedelta(hours=36))
    store.add("in two hours", event_date=now + timedelta(hours=2))
    store.add("plain todo")

    past_24 = store.read_past_events(now, within=timedelta(hours=24))
    past_48 = store.read_past_events(now, within=timedelta(hours=48))

    assert [e.text for e in past_24] == ["20h ago", "2h ago"]
    assert [e.text for e in past_48] == ["36h ago", "20h ago", "2h ago"]


def test_read_past_events_includes_boundaries(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("right now", event_date=now)
    store.add("exactly 24h ago", event_date=now - timedelta(hours=24))
    store.add("just over 24h ago", event_date=now - timedelta(hours=24, minutes=1))

    past = store.read_past_events(now, within=timedelta(hours=24))

    assert [e.text for e in past] == ["exactly 24h ago", "right now"]


def test_read_past_deadlines_windows_and_excludes_events(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("due 4h ago", deadline=now - timedelta(hours=4))
    store.add("due 20h ago", deadline=now - timedelta(hours=20))
    store.add("due last week", deadline=now - timedelta(days=7))
    store.add("due later", deadline=now + timedelta(hours=2))
    store.add("an event", event_date=now - timedelta(hours=2))
    store.add("plain todo")

    past = store.read_past_deadlines(now, within=timedelta(hours=24))

    assert [e.text for e in past] == ["due 20h ago", "due 4h ago"]


def test_read_upcoming_deadlines_within_48h(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    now = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)
    store.add("due 10h", deadline=now + timedelta(hours=10))
    store.add("due 36h", deadline=now + timedelta(hours=36))
    store.add("due 72h", deadline=now + timedelta(hours=72))

    assert [e.text for e in store.read_upcoming_deadlines(now, within=timedelta(hours=24))] == [
        "due 10h"
    ]
    assert [e.text for e in store.read_upcoming_deadlines(now, within=timedelta(hours=48))] == [
        "due 10h",
        "due 36h",
    ]


# -- Rendering: multi-day and past titles / span / placement ---------------

def test_format_event_timeline_next_48h_title_and_ruler():
    box = format_event_timeline(
        [_event(30.0, "18:00", "Tomorrow")],
        WIDTH,
        direction="next",
        hours=48,
    )
    lines = box.split("\n")
    assert "Next 48 hours" in lines[0]
    labels = lines[1]
    assert labels.lstrip("│").lstrip().startswith("0")
    assert "48" in labels
    assert "24" in labels


def test_format_event_timeline_past_24h_title_and_placement():
    # On a past window the axis is remapped 0..duration (left = furthest past).
    box = format_event_timeline(
        [_event(4.0, "08:00", "older"), _event(22.0, "10:00", "recent")],
        WIDTH,
        direction="past",
        hours=24,
    )
    lines = box.split("\n")
    assert "Past 24 hours" in lines[0]
    older_left = lines[3].index("┌")
    recent_left = lines[6].index("┌")
    assert older_left < recent_left


def test_format_event_timeline_past_48h_title():
    box = format_event_timeline(
        [_event(10.0, "02:00", "two days ago")],
        WIDTH,
        direction="past",
        hours=48,
    )
    assert "Past 48 hours" in box.split("\n")[0]
    assert "48" in box.split("\n")[1]


def test_format_event_timeline_empty_forced_frame_is_titled():
    box = format_event_timeline(
        [], WIDTH, direction="next", hours=48, show_empty=True
    )
    lines = box.split("\n")
    assert lines[0].startswith("┌") and "Next 48 hours" in lines[0]
    assert "nothing scheduled" in lines[0]
    assert lines[-1].startswith("└")
    assert len(lines) == timeline_line_count(0, show_empty=True)
    assert all(len(line) == WIDTH for line in lines)


def test_timeline_payload_carries_window_metadata():
    items = [_event(2.0, "14:00", "Meeting")]
    payload = timeline_payload(items, direction="past", hours=48)
    assert payload.startswith(TIMELINE_PAYLOAD_MARKER)
    rendered = format_notes_overlay_text(payload, WIDTH)
    assert "Past 48 hours" in rendered
    assert "Meeting" in rendered


def test_timeline_payload_force_empty_frame():
    payload = timeline_payload([], direction="next", hours=72, force_empty=True)
    assert payload.startswith(TIMELINE_PAYLOAD_MARKER)
    rendered = format_notes_overlay_text(payload, WIDTH)
    assert "Next 72 hours" in rendered
    assert "nothing scheduled" in rendered


# -- Controller: cycle hotkeys, default, empty cycled frame ----------------

def test_default_open_is_next_24h(tmp_path):
    controller, overlay, _store = _controller(
        tmp_path, events=[("dentist", timedelta(hours=3))]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._timeline_direction == "next"
    assert controller._timeline_hours == 24
    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert "Next 24 hours" in rendered


def test_cycle_next_hotkey_steps_24_to_48(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    now = datetime.now().astimezone()
    store.add("in 36 hours", event_date=now + timedelta(hours=36))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Default next-24 has no items in range → no timeline yet.
    assert TIMELINE_PAYLOAD_MARKER not in (overlay.last_update() or "")
    controller.handle(_key(ecodes.KEY_W), shift_down=set())
    assert controller._timeline_direction == "next"
    assert controller._timeline_hours == 48
    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert "Next 48 hours" in rendered
    assert "in 36 hours" in rendered


def test_cycle_past_hotkey_shows_past_window(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    now = datetime.now().astimezone()
    store.add("two hours ago", event_date=now - timedelta(hours=2))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_key(ecodes.KEY_Q), shift_down=set())
    assert controller._timeline_direction == "past"
    assert controller._timeline_hours == 24
    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert "Past 24 hours" in rendered
    assert "two hours ago" in rendered


def test_cycle_past_steps_24_to_48(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    now = datetime.now().astimezone()
    store.add("36h ago", event_date=now - timedelta(hours=36))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_key(ecodes.KEY_Q), shift_down=set())  # past 24
    assert "Past 24 hours" in format_notes_overlay_text(overlay.last_update(), 100)
    # empty past-24 still titled because user cycled
    controller.handle(_key(ecodes.KEY_Q), shift_down=set())  # past 48
    assert controller._timeline_hours == 48
    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert "Past 48 hours" in rendered
    assert "36h ago" in rendered


def test_cycle_empty_window_keeps_titled_frame(tmp_path):
    controller, overlay, _store = _controller(tmp_path, events=[("plain", None)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert TIMELINE_PAYLOAD_MARKER not in (overlay.last_update() or "")
    controller.handle(_key(ecodes.KEY_W), shift_down=set())
    body = overlay.last_update()
    assert body.startswith(TIMELINE_PAYLOAD_MARKER)
    rendered = format_notes_overlay_text(body, 100)
    assert "Next 48 hours" in rendered
    assert "nothing scheduled" in rendered


def test_cycle_clamps_at_max_hours(tmp_path):
    from src.hotkey.notes_mode import TIMELINE_WINDOW_MAX_HOURS

    controller, _overlay, _store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    steps = TIMELINE_WINDOW_MAX_HOURS // 24 + 5
    for _ in range(steps):
        controller.handle(_key(ecodes.KEY_W), shift_down=set())
    assert controller._timeline_hours == TIMELINE_WINDOW_MAX_HOURS
    assert controller._timeline_direction == "next"


def test_timeline_window_resets_on_close(tmp_path):
    controller, _overlay, store = _controller(tmp_path)
    now = datetime.now().astimezone()
    store.add("ago", event_date=now - timedelta(hours=2))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_key(ecodes.KEY_Q), shift_down=set())
    assert controller._timeline_direction == "past"
    controller.reset(force=True)
    assert controller._timeline_direction == "next"
    assert controller._timeline_hours == 24
    assert controller._timeline_user_cycled is False
    assert controller._event_timeline_text == ""


def test_switching_direction_restarts_at_24h(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    now = datetime.now().astimezone()
    store.add("soon", event_date=now + timedelta(hours=2))
    store.add("ago", event_date=now - timedelta(hours=2))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_key(ecodes.KEY_W), shift_down=set())  # next 48
    assert controller._timeline_hours == 48
    controller.handle(_key(ecodes.KEY_Q), shift_down=set())  # past 24
    assert controller._timeline_direction == "past"
    assert controller._timeline_hours == 24
    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert "Past 24 hours" in rendered
    assert "ago" in rendered


def test_cycle_keys_are_adjacent_letter_row(tmp_path):
    """Q (past) and W (next) are neighboring top-row letters, not distant keys."""
    from src.hotkey.notes_mode import (
        TIMELINE_CYCLE_NEXT_KEYCODE,
        TIMELINE_CYCLE_PAST_KEYCODE,
    )

    assert TIMELINE_CYCLE_PAST_KEYCODE == ecodes.KEY_Q
    assert TIMELINE_CYCLE_NEXT_KEYCODE == ecodes.KEY_W
    controller, _overlay, _store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_key(ecodes.KEY_W), shift_down=set())
    assert controller._timeline_direction == "next"
    assert controller._timeline_hours == 48
    controller.handle(_key(ecodes.KEY_Q), shift_down=set())
    assert controller._timeline_direction == "past"
    assert controller._timeline_hours == 24


def _key(code, value=1):
    """Build a synthetic key event for controller.handle tests."""
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


# -- Recurring occurrences in the rolling window ----------------------------


def _recurring_event(store, text, offset):
    """Store a weekly template whose next instance lands ``offset`` from now.

    The template is dated one week before the target moment (same weekday and
    wall-clock time), so the rule has already started and its instance falls on
    ``now + offset``.

    Args:
        store: The :class:`NotesStore` to add the note to.
        text: Note text.
        offset: Signed :class:`~datetime.timedelta` from now to the instance.
    """
    from src.notes.notes_store import RECURRENCE_WEEKDAY_CODES

    moment = datetime.now().astimezone() + offset
    store.add(text, event_date=moment - timedelta(days=7))
    store.update_recurrence_at(
        0, f"weekly:{RECURRENCE_WEEKDAY_CODES[moment.weekday()]}"
    )


def test_timeline_shows_a_recurring_instance_in_the_next_window(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _recurring_event(store, "standup", timedelta(hours=3))

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert "Next 24 hours" in rendered
    assert "standup" in rendered


def test_timeline_shows_a_recurring_instance_in_the_past_window(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _recurring_event(store, "standup", timedelta(hours=-3))

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_key(ecodes.KEY_Q), shift_down=set())

    rendered = format_notes_overlay_text(overlay.last_update(), 100)
    assert "Past 24 hours" in rendered
    assert "standup" in rendered


def test_recurring_instance_outside_the_window_stays_off_the_timeline(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    _recurring_event(store, "standup", timedelta(days=3))

    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert "Next 24 hours" not in overlay.last_update()
