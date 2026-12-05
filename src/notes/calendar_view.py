"""Calendar and recurring-agenda rendering for the notes overlay.

These helpers build the two date-oriented overlay screens:

* :func:`render_calendar` — the month grid with dated notes marked, followed by
  the month's events (recurring rules expanded into the days they fire on).
* :func:`render_recurring` — the recurring tab: every weekly template plus the
  instances that fall inside the browsed week.

Both are pure functions of a :class:`~src.notes.notes_store.NotesStore` and the
browsed month/week, so they carry no overlay state and can be rendered and
asserted without a controller. Month names and weekday abbreviations are
hardcoded here so the output never depends on the process locale.

Extracted from :mod:`src.hotkey.notes_mode` during the notes-monolith
breakdown; behavior is unchanged.
"""

from __future__ import annotations

import calendar
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from .hint_line import join_hint_segments
from .notes_store import (
    EventOccurrence,
    recurrence_label,
    recurrence_window_label,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .notes_store import NotesStore


# Keep weekday labels stable regardless of the process locale.
WEEKDAY_ABBREVIATIONS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
# Stable month names so the calendar header never depends on the process locale.
# Index 0 is unused so the tuple can be indexed by the 1-12 month number.
MONTH_NAMES = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def month_occurrences(
    store: "NotesStore", year: int, month: int
) -> list[EventOccurrence]:
    """Return the recurring instances falling inside the shown month.

    The window spans the first instant of the shown month to the last instant
    before the next month begins, in the local timezone, so every firing day of
    the month is covered exactly once.

    Args:
        store: The notes store that expands recurrence rules.
        year: The shown year.
        month: The shown month, 1-12.

    Returns:
        The instances inside the shown month, earliest first.
    """
    tzinfo = datetime.now().astimezone().tzinfo
    start = datetime(year, month, 1, tzinfo=tzinfo)
    if month == 12:
        end = datetime(year + 1, 1, 1, tzinfo=tzinfo)
    else:
        end = datetime(year, month + 1, 1, tzinfo=tzinfo)
    return store.recurring_occurrences(start, end - timedelta(seconds=1))


def render_calendar(store: "NotesStore", year: int, month: int) -> str:
    """Return the month grid with dated notes marked, plus their list.

    Plain events are placed on their own date; recurring notes are rules, so
    every instance the rule produces inside the shown month is expanded and
    listed with the repeat marker. The template's own date is never drawn —
    only the days it actually fires on.

    Args:
        store: The notes store to read events from.
        year: The shown year.
        month: The shown month, 1-12.

    Returns:
        The rendered calendar screen, newline separated.
    """
    events = store.read_events()
    month_entries: list[tuple[datetime, str, bool]] = []
    event_days: set[int] = set()
    for entry in events:
        if entry.is_recurring():
            continue
        local = entry.event_date_datetime().astimezone()
        if local.year == year and local.month == month:
            month_entries.append((local, entry.text, False))
            event_days.add(local.day)
    for occurrence in month_occurrences(store, year, month):
        local = occurrence.start.astimezone()
        month_entries.append((local, occurrence.entry.text, True))
        event_days.add(local.day)
    month_entries.sort(key=lambda item: (item[0], item[1]))
    lines = [f"📅 {MONTH_NAMES[month]} {year}"]
    lines.append(" ".join(WEEKDAY_ABBREVIATIONS))
    for week in calendar.monthcalendar(year, month):
        cells: list[str] = []
        for day in week:
            if day == 0:
                cells.append("   ")
            elif day in event_days:
                cells.append(f"•{day:>2d}")
            else:
                cells.append(f"{day:>3d}")
        lines.append(" ".join(cells))
    if month_entries:
        for local, text, repeating in month_entries:
            weekday = WEEKDAY_ABBREVIATIONS[local.weekday()]
            marker = "🔁" if repeating else "📅"
            lines.append(f"{marker} {weekday} {local:%H:%M %d.%m.%Y} — {text}")
    elif events:
        lines.append("no events this month — ←/→ browse months")
    else:
        lines.append("no events yet — press v on a note to date it")
    lines.append(join_hint_segments("←/→ month", "↑/↓ year", "c/esc close"))
    return "\n".join(lines)


def week_bounds(week_offset: int) -> tuple[datetime, datetime]:
    """Return the shown week's local [Monday 00:00, Sunday 23:59:59] span.

    Args:
        week_offset: Weeks away from the current week; 0 is this week.

    Returns:
        The inclusive local start and end of the browsed week.
    """
    today = datetime.now().astimezone()
    monday = today.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=today.weekday()
    )
    start = monday + timedelta(weeks=week_offset)
    return start, start + timedelta(days=7) - timedelta(seconds=1)


def render_recurring(store: "NotesStore", week_offset: int) -> str:
    """Return the recurring tab: repeat rules plus the shown week's agenda.

    The header block lists every weekly template with its weekday label and
    wall-clock time; below it the instances that fall inside the shown week are
    laid out day by day, so a rule and what it actually produces are visible
    together.

    Args:
        store: The notes store to read templates and instances from.
        week_offset: Weeks away from the current week; 0 is this week.

    Returns:
        The rendered recurring screen, newline separated.
    """
    templates = store.read_recurring_events()
    lines = ["🔁 Recurring events"]
    if not templates:
        lines.append("no recurring events yet — press e on a note, then 1-7")
        lines.append(join_hint_segments("F3/esc close"))
        return "\n".join(lines)
    for entry in templates:
        local = entry.event_date_datetime().astimezone()
        label = recurrence_label(entry.recurrence)
        window = recurrence_window_label(
            entry.recurrence_start, entry.recurrence_end
        )
        suffix = f" ({window})" if window else ""
        lines.append(f"🔁 {label}{suffix} {local:%H:%M} — {entry.text}")
    start, end = week_bounds(week_offset)
    lines.append(f"— week of {start:%d.%m.%Y} —")
    occurrences = store.recurring_occurrences(start, end)
    if occurrences:
        for occurrence in occurrences:
            moment = occurrence.start.astimezone()
            weekday = WEEKDAY_ABBREVIATIONS[moment.weekday()]
            lines.append(
                f"{weekday} {moment:%d.%m} {moment:%H:%M} — {occurrence.entry.text}"
            )
    else:
        lines.append("no instances this week — ←/→ browse weeks")
    lines.append(
        join_hint_segments("←/→ week", "home this week", "F3/esc close")
    )
    return "\n".join(lines)
