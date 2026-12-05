"""Tests for the extracted calendar/recurring renderers.

Cover the month grid, the recurring agenda, week bounds, and the notes-mode
controller delegation so the notes-monolith breakdown cannot silently change
what these two overlay screens print.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.notes import calendar_view
from src.notes.hint_line import join_hint_segments


class _FakeEntry:
    """Minimal stand-in for :class:`src.notes.notes_store.NoteEntry`."""

    def __init__(self, text, when, recurrence=None, start=None, end=None):
        self.text = text
        self._when = when
        self.recurrence = recurrence
        self.recurrence_start = start
        self.recurrence_end = end

    def is_recurring(self):
        return bool(self.recurrence)

    def event_date_datetime(self):
        return self._when


class _FakeOccurrence:
    def __init__(self, start, entry):
        self.start = start
        self.entry = entry


class _FakeStore:
    """Store double returning fixed events, templates, and occurrences."""

    def __init__(self, events=(), templates=(), occurrences=()):
        self._events = list(events)
        self._templates = list(templates)
        self._occurrences = list(occurrences)
        self.windows: list[tuple[datetime, datetime]] = []

    def read_events(self):
        return list(self._events)

    def read_recurring_events(self):
        return list(self._templates)

    def recurring_occurrences(self, start, end):
        self.windows.append((start, end))
        return [o for o in self._occurrences if start <= o.start <= end]


def _local(year, month, day, hour=9, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


def test_join_hint_segments_uses_double_space():
    assert join_hint_segments("a", "b") == "a  b"


def test_render_calendar_marks_event_days_and_lists_them():
    store = _FakeStore(events=[_FakeEntry("dentist", _local(2026, 3, 12, 14, 30))])
    out = calendar_view.render_calendar(store, 2026, 3)
    lines = out.splitlines()
    assert lines[0] == "📅 March 2026"
    assert lines[1] == "Mon Tue Wed Thu Fri Sat Sun"
    assert any("•12" in line for line in lines[2:7])
    assert "📅 Thu 14:30 12.03.2026 — dentist" in lines
    assert lines[-1] == join_hint_segments("←/→ month", "↑/↓ year", "c/esc close")


def test_render_calendar_expands_recurring_into_firing_days():
    template = _FakeEntry("standup", _local(2026, 3, 2), recurrence="0")
    store = _FakeStore(
        events=[template],
        occurrences=[_FakeOccurrence(_local(2026, 3, 9), template)],
    )
    out = calendar_view.render_calendar(store, 2026, 3)
    # The template's own date is not drawn, only the day the rule fires on.
    assert "• 9" in out
    assert "🔁 Mon 09:00 09.03.2026 — standup" in out
    assert "02.03.2026" not in out


def test_render_calendar_empty_states():
    assert "no events yet" in calendar_view.render_calendar(_FakeStore(), 2026, 3)
    store = _FakeStore(events=[_FakeEntry("later", _local(2026, 5, 4))])
    assert "no events this month" in calendar_view.render_calendar(store, 2026, 3)


def test_month_occurrences_window_covers_whole_month():
    store = _FakeStore()
    calendar_view.month_occurrences(store, 2026, 12)
    start, end = store.windows[0]
    assert (start.year, start.month, start.day) == (2026, 12, 1)
    assert (end.year, end.month, end.day) == (2026, 12, 31)
    assert (end.hour, end.minute, end.second) == (23, 59, 59)


def test_week_bounds_spans_monday_to_sunday():
    start, end = calendar_view.week_bounds(0)
    assert start.weekday() == 0
    assert (start.hour, start.minute, start.second) == (0, 0, 0)
    assert end - start == timedelta(days=7) - timedelta(seconds=1)
    later, _ = calendar_view.week_bounds(2)
    assert later - start == timedelta(weeks=2)


def test_render_recurring_without_templates():
    out = calendar_view.render_recurring(_FakeStore(), 0)
    assert "no recurring events yet" in out
    assert out.splitlines()[-1] == join_hint_segments("F3/esc close")


def test_render_recurring_lists_templates_and_week_instances():
    template = _FakeEntry("gym", _local(2026, 3, 2, 7, 15), recurrence="0")
    start, _end = calendar_view.week_bounds(0)
    store = _FakeStore(
        templates=[template],
        occurrences=[_FakeOccurrence(start + timedelta(hours=7), template)],
    )
    out = calendar_view.render_recurring(store, 0)
    assert out.splitlines()[0] == "🔁 Recurring events"
    assert "07:15 — gym" in out
    assert f"— week of {start:%d.%m.%Y} —" in out
    assert out.splitlines()[-1] == join_hint_segments(
        "←/→ week", "home this week", "F3/esc close"
    )


def test_render_recurring_reports_empty_week():
    template = _FakeEntry("gym", _local(2026, 3, 2, 7, 15), recurrence="0")
    out = calendar_view.render_recurring(_FakeStore(templates=[template]), 3)
    assert "no instances this week" in out


@pytest.mark.parametrize(
    "method, patched, module_name",
    [
        ("_render_calendar", "_render_calendar_screen", "notes_mode_rendering"),
        ("_calendar_month_occurrences", "_month_occurrences", "notes_mode_scheduling"),
    ],
)
def test_controller_delegates_calendar_to_module(
    monkeypatch, method, patched, module_name
):
    """The controller only supplies its browsed month to the renderer.

    ``module_name`` names the module that owns the delegating method, so the
    patch lands on the reference the method actually resolves after the
    rendering mixin extraction.
    """
    import importlib

    from src.hotkey import notes_mode

    target = importlib.import_module(f"src.hotkey.{module_name}")

    controller = notes_mode.NotesModeController.__new__(
        notes_mode.NotesModeController
    )
    store = _FakeStore()
    controller.store = store
    controller._calendar_year = 2026
    controller._calendar_month = 3
    seen = {}

    def fake(passed_store, year, month):
        seen["args"] = (passed_store, year, month)
        return "rendered"

    monkeypatch.setattr(target, patched, fake)
    assert getattr(controller, method)() == "rendered"
    assert seen["args"] == (store, 2026, 3)


def test_controller_delegates_recurring_to_module(monkeypatch):
    """The recurring tab renders from the browsed week offset alone."""
    from src.hotkey import notes_mode, notes_mode_rendering

    controller = notes_mode.NotesModeController.__new__(
        notes_mode.NotesModeController
    )
    store = _FakeStore()
    controller.store = store
    controller._recurring_week_offset = 4
    seen = {}

    def fake(passed_store, offset):
        seen["args"] = (passed_store, offset)
        return "recurring"

    monkeypatch.setattr(notes_mode_rendering, "_render_recurring_screen", fake)
    assert controller._render_recurring() == "recurring"
    assert seen["args"] == (store, 4)
    assert controller._recurring_week_bounds() == calendar_view.week_bounds(4)
