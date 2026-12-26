"""Tests for weekly recurring events.

A *recurring event* is an ordinary event note (it carries an ``event_date``)
plus a ``recurrence`` rule naming the weekdays it repeats on, e.g.
``"weekly:MO,WE,FR"``. The stored ``event_date`` is the template: it supplies
the wall-clock time of day and the first day the rule may fire, while
``event_end`` supplies the duration. Concrete instances are *generated* by
:meth:`NotesStore.recurring_occurrences` rather than stored, so one note can
feed the recurring tab, the month calendar, and the rolling next-24-hours bar.
"""

import json
from datetime import date, datetime, timedelta

import pytest

from src.notes.notes_store import (
    EventOccurrence,
    NotesStore,
    RecurrenceRule,
    RECURRENCE_WEEKDAY_CODES,
    recurrence_label,
    recurrence_window_label,
)


def _store(tmp_path):
    return NotesStore(path=tmp_path / "notes.json", collection="current_notes")


def _local(year, month, day, hour=9, minute=0):
    """Build a timezone-aware local datetime for event fixtures."""
    return datetime(year, month, day, hour, minute).astimezone()


# 2026-07-06 is a Monday, so weekday fixtures read naturally from there.
MONDAY = _local(2026, 7, 6, 9, 0)


# ---------------------------------------------------------------------------
# Rule parsing and normalization
# ---------------------------------------------------------------------------


def test_weekday_codes_are_monday_first():
    """The code tuple indexes match datetime.weekday() (Monday == 0)."""
    assert RECURRENCE_WEEKDAY_CODES == ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
    assert RECURRENCE_WEEKDAY_CODES[MONDAY.weekday()] == "MO"


def test_recurrence_normalizes_weekday_indices_to_a_sorted_rule(tmp_path):
    """Selected weekdays persist as a deduplicated, Monday-first rule string."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    updated = store.update_recurrence_at(0, [4, 0, 2, 0])
    assert updated is not None
    assert updated.recurrence == "weekly:MO,WE,FR"
    assert updated.recurrence_weekdays() == (0, 2, 4)
    assert updated.is_recurring() is True


def test_recurrence_accepts_a_rule_string(tmp_path):
    """A caller may hand over the compact rule form directly."""
    store = _store(tmp_path)
    store.add("gym", event_date=MONDAY)
    updated = store.update_recurrence_at(0, "weekly:tu,th")
    assert updated is not None
    assert updated.recurrence == "weekly:TU,TH"


def test_recurrence_survives_a_reopen(tmp_path):
    """The rule is persisted, not just held in memory."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_entries_sorted()[0].recurrence == "weekly:MO"


def test_clearing_recurrence_leaves_a_plain_event(tmp_path):
    """Dropping every weekday clears the rule and the note becomes one-off."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0, 1])
    cleared = store.update_recurrence_at(0, [])
    assert cleared is not None
    assert cleared.recurrence is None
    assert cleared.is_recurring() is False
    assert cleared.event_date is not None


def test_recurrence_is_refused_on_a_note_without_an_event_date(tmp_path):
    """A rule needs a template time, so an undated note cannot recur."""
    store = _store(tmp_path)
    store.add("someday")
    updated = store.update_recurrence_at(0, [0])
    assert updated is not None
    assert updated.recurrence is None


def test_clearing_the_event_date_drops_the_recurrence(tmp_path):
    """Removing the template time removes the rule hanging off it."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    cleared = store.update_event_date_at(0, None)
    assert cleared is not None
    assert cleared.recurrence is None


def test_out_of_range_index_returns_none(tmp_path):
    store = _store(tmp_path)
    assert store.update_recurrence_at(3, [0]) is None


@pytest.mark.parametrize("bad", ["weekly:XX", "daily:MO", "MO,TU", "weekly:"])
def test_invalid_rule_strings_are_rejected(tmp_path, bad):
    """A malformed rule raises rather than silently persisting garbage."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    with pytest.raises(ValueError):
        store.update_recurrence_at(0, bad)


def test_unknown_weekday_index_is_rejected(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    with pytest.raises(ValueError):
        store.update_recurrence_at(0, [7])


def test_recurrence_label_renders_the_selected_weekdays():
    """The tab and hint lines share one human-readable rule label."""
    assert recurrence_label("weekly:MO,WE,FR") == "Mon, Wed, Fri"
    assert recurrence_label(None) == ""


def test_recurrence_rule_compatibility_methods_use_the_native_calendar():
    """Retained rule methods delegate canonical formatting and day matching.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    rule = RecurrenceRule(kind="monthly", monthdays=(31,))
    assert rule.canonical() == "monthly:31"
    assert rule.matches(date(2026, 3, 31)) is True
    assert rule.matches(date(2026, 2, 28)) is False
    print(None)


def test_recurrence_rejects_non_integer_weekdays_without_changes(tmp_path):
    """Native weekday validation rejects booleans, floats, and strings safely.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    for bad in ([True], [1.0], ["1"]):
        with pytest.raises(ValueError, match="weekdays"):
            store.update_recurrence_at(0, bad)
        assert store.read_entries_sorted()[0].recurrence == "weekly:MO"
    print(None)


def test_add_accepts_a_recurrence_rule(tmp_path):
    """Compose can create a recurring event in one write."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY, recurrence="weekly:MO,FR")
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO,FR"


def test_add_drops_a_recurrence_without_an_event_date(tmp_path):
    store = _store(tmp_path)
    store.add("standup", recurrence="weekly:MO")
    assert store.read_entries_sorted()[0].recurrence is None


# ---------------------------------------------------------------------------
# Reading recurring notes
# ---------------------------------------------------------------------------


def test_read_recurring_events_lists_only_ruled_notes(tmp_path):
    """The recurring tab's data source skips plain events and undated notes."""
    store = _store(tmp_path)
    store.add("plain event", event_date=MONDAY)
    store.add("undated")
    store.add("standup", event_date=MONDAY + timedelta(hours=1))
    store.update_recurrence_at(store_index(store, "standup"), [0, 2])
    recurring = store.read_recurring_events()
    assert [entry.text for entry in recurring] == ["standup"]


def store_index(store, text):
    """Return the sorted index of the note whose text matches ``text``."""
    for index, entry in enumerate(store.read_entries_sorted()):
        if entry.text == text:
            return index
    raise AssertionError(f"note not found: {text}")


def test_read_recurring_events_sorts_by_time_of_day(tmp_path):
    """Templates are ordered by wall-clock time so the tab reads like a agenda."""
    store = _store(tmp_path)
    store.add("evening", event_date=_local(2026, 7, 6, 20, 0))
    store.update_recurrence_at(store_index(store, "evening"), [0])
    store.add("morning", event_date=_local(2026, 7, 8, 7, 30))
    store.update_recurrence_at(store_index(store, "morning"), [2])
    assert [entry.text for entry in store.read_recurring_events()] == [
        "morning",
        "evening",
    ]


# ---------------------------------------------------------------------------
# Occurrence expansion
# ---------------------------------------------------------------------------


def test_occurrences_land_on_every_selected_weekday(tmp_path):
    """A Mon/Wed/Fri rule yields three instances inside one week."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0, 2, 4])
    occurrences = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=6))
    assert [occurrence.start.date().isoformat() for occurrence in occurrences] == [
        "2026-07-06",
        "2026-07-08",
        "2026-07-10",
    ]
    assert all(
        occurrence.start.hour == 9 and occurrence.start.minute == 0
        for occurrence in occurrences
    )


def test_occurrences_keep_the_template_wall_clock_time(tmp_path):
    """The rule repeats the time of day the user entered, not a UTC instant."""
    store = _store(tmp_path)
    store.add("gym", event_date=_local(2026, 7, 6, 6, 45))
    store.update_recurrence_at(0, [1])
    (occurrence,) = store.recurring_occurrences(
        _local(2026, 7, 6), _local(2026, 7, 12)
    )
    assert (occurrence.start.hour, occurrence.start.minute) == (6, 45)
    assert occurrence.start.date().isoformat() == "2026-07-07"


def test_occurrences_carry_the_template_duration(tmp_path):
    """``event_end`` becomes each instance's duration."""
    store = _store(tmp_path)
    store.add(
        "review",
        event_date=MONDAY,
        event_end=MONDAY + timedelta(minutes=90),
    )
    store.update_recurrence_at(0, [0])
    (occurrence,) = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=3))
    assert occurrence.end is not None
    assert occurrence.end - occurrence.start == timedelta(minutes=90)


def test_point_occurrences_have_no_end(tmp_path):
    store = _store(tmp_path)
    store.add("ping", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    (occurrence,) = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=3))
    assert occurrence.end is None


def test_occurrences_never_precede_the_template_date(tmp_path):
    """The rule starts at the template, so earlier weeks stay empty."""
    store = _store(tmp_path)
    store.add("standup", event_date=_local(2026, 7, 8, 9, 0))  # Wednesday
    store.update_recurrence_at(0, [0, 2])  # Mon + Wed
    occurrences = store.recurring_occurrences(
        _local(2026, 7, 1), _local(2026, 7, 10)
    )
    # The Monday before the template (2026-07-06) is skipped.
    assert [occurrence.start.date().isoformat() for occurrence in occurrences] == [
        "2026-07-08"
    ]


def test_occurrence_window_is_closed_on_both_ends(tmp_path):
    """Instances exactly on the window bounds are included."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    exact = store.recurring_occurrences(MONDAY, MONDAY)
    assert len(exact) == 1
    assert store.recurring_occurrences(
        MONDAY + timedelta(minutes=1), MONDAY + timedelta(hours=23)
    ) == []


def test_occurrences_expose_the_owning_note(tmp_path):
    """Renderers need the note's text, priority, and stable id."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    (occurrence,) = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=1))
    assert isinstance(occurrence, EventOccurrence)
    assert occurrence.entry.text == "standup"


def test_occurrences_span_several_weeks(tmp_path):
    """A weekly rule keeps firing past the first week."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    occurrences = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=21))
    assert [occurrence.start.date().isoformat() for occurrence in occurrences] == [
        "2026-07-06",
        "2026-07-13",
        "2026-07-20",
        "2026-07-27",
    ]


def test_occurrences_are_sorted_across_notes(tmp_path):
    """Instances from different templates interleave chronologically."""
    store = _store(tmp_path)
    store.add("evening", event_date=_local(2026, 7, 6, 20, 0))
    store.update_recurrence_at(store_index(store, "evening"), [0, 1])
    store.add("morning", event_date=_local(2026, 7, 6, 7, 0))
    store.update_recurrence_at(store_index(store, "morning"), [0, 1])
    labels = [
        (occurrence.start.date().isoformat(), occurrence.entry.text)
        # Whole days, so both the 07:00 and the 20:00 slot fall inside.
        for occurrence in store.recurring_occurrences(
            _local(2026, 7, 6, 0, 0), _local(2026, 7, 8, 0, 0)
        )
    ]
    assert labels == [
        ("2026-07-06", "morning"),
        ("2026-07-06", "evening"),
        ("2026-07-07", "morning"),
        ("2026-07-07", "evening"),
    ]


def test_no_recurring_notes_yields_no_occurrences(tmp_path):
    store = _store(tmp_path)
    store.add("plain event", event_date=MONDAY)
    assert store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=7)) == []


# ---------------------------------------------------------------------------
# One-off event windows stay free of templates
# ---------------------------------------------------------------------------


def test_upcoming_events_exclude_recurring_templates(tmp_path):
    """The rolling bar draws generated instances, so templates must not double up."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    upcoming = store.read_upcoming_events(
        MONDAY - timedelta(hours=1), timedelta(hours=24)
    )
    assert upcoming == []


def test_past_events_exclude_recurring_templates(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    assert (
        store.read_past_events(MONDAY + timedelta(hours=1), timedelta(hours=24)) == []
    )


def test_plain_events_still_reach_the_upcoming_window(tmp_path):
    """Excluding templates must not hide ordinary events."""
    store = _store(tmp_path)
    store.add("one off", event_date=MONDAY)
    upcoming = store.read_upcoming_events(
        MONDAY - timedelta(hours=1), timedelta(hours=24)
    )
    assert [entry.text for entry in upcoming] == ["one off"]


# ---------------------------------------------------------------------------
# Optional recurrence window ("from day X" / "until day X")
# ---------------------------------------------------------------------------


def test_recurrence_window_defaults_to_unbounded(tmp_path):
    """A fresh rule keeps both bounds open — the historical behavior."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    updated = store.update_recurrence_at(0, [0])
    assert updated is not None
    assert updated.recurrence_start is None and updated.recurrence_end is None
    assert updated.recurrence_start_date() is None
    assert updated.recurrence_end_date() is None
    assert recurrence_window_label(None, None) == ""


def test_recurrence_start_delays_the_first_instance(tmp_path):
    """"From day X" skips otherwise-matching days before X."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    store.update_recurrence_window_at(0, "2026-07-20", None)
    occurrences = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=27))
    assert [item.start.date().isoformat() for item in occurrences] == [
        "2026-07-20",
        "2026-07-27",
    ]


def test_recurrence_start_may_precede_the_template_day(tmp_path):
    """An explicit start replaces the template day as the floor."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    store.update_recurrence_window_at(0, "2026-06-22", None)
    occurrences = store.recurring_occurrences(
        _local(2026, 6, 20), MONDAY + timedelta(days=1)
    )
    assert [item.start.date().isoformat() for item in occurrences] == [
        "2026-06-22",
        "2026-06-29",
        "2026-07-06",
    ]


def test_recurrence_end_stops_the_rule(tmp_path):
    """"Until day X" drops matching days after X, inclusive of X itself."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    store.update_recurrence_window_at(0, None, "2026-07-13")
    occurrences = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=27))
    assert [item.start.date().isoformat() for item in occurrences] == [
        "2026-07-06",
        "2026-07-13",
    ]


def test_recurrence_window_bounds_both_ends(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0, 2])
    updated = store.update_recurrence_window_at(0, "2026-07-08", "2026-07-13")
    assert updated is not None
    assert (updated.recurrence_start, updated.recurrence_end) == (
        "2026-07-08",
        "2026-07-13",
    )
    occurrences = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=27))
    assert [item.start.date().isoformat() for item in occurrences] == [
        "2026-07-08",
        "2026-07-13",
    ]


def test_recurrence_window_accepts_dates_and_datetimes(tmp_path):
    """Callers may hand over date/datetime objects; only the day is stored."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    updated = store.update_recurrence_window_at(
        0, date(2026, 7, 6), _local(2026, 7, 27, 23, 30)
    )
    assert updated is not None
    assert (updated.recurrence_start, updated.recurrence_end) == (
        "2026-07-06",
        "2026-07-27",
    )


def test_recurrence_window_clears_with_none(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    store.update_recurrence_window_at(0, "2026-07-20", "2026-07-27")
    cleared = store.update_recurrence_window_at(0, None, "")
    assert cleared is not None
    assert cleared.recurrence_start is None and cleared.recurrence_end is None


def test_recurrence_window_rejects_an_inverted_pair(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    with pytest.raises(ValueError):
        store.update_recurrence_window_at(0, "2026-07-27", "2026-07-06")


def test_recurrence_window_rejects_unparsable_bounds(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    with pytest.raises(ValueError):
        store.update_recurrence_window_at(0, "next monday", None)


def test_recurrence_window_is_dropped_without_a_rule(tmp_path):
    """Bounds describe a rule; a plain event cannot carry them."""
    store = _store(tmp_path)
    store.add("one off", event_date=MONDAY)
    updated = store.update_recurrence_window_at(0, "2026-07-20", None)
    assert updated is not None
    assert updated.recurrence_start is None and updated.recurrence_end is None


def test_clearing_the_recurrence_clears_its_window(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    store.update_recurrence_window_at(0, "2026-07-20", "2026-07-27")
    cleared = store.update_recurrence_at(0, [])
    assert cleared is not None
    assert cleared.recurrence is None
    assert cleared.recurrence_start is None and cleared.recurrence_end is None


def test_clearing_the_event_date_clears_the_window(tmp_path):
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    store.update_recurrence_window_at(0, "2026-07-20", None)
    cleared = store.update_event_date_at(0, None)
    assert cleared is not None
    assert cleared.recurrence_start is None and cleared.recurrence_end is None


def test_unreadable_stored_bounds_are_ignored(tmp_path):
    """A bound written by a newer checkout must not crash expansion."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    store.update_recurrence_at(0, [0])
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    document["current_notes"][0]["recurrence_start"] = "every other monday"
    (tmp_path / "notes.json").write_text(json.dumps(document), encoding="utf-8")
    occurrences = store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=6))
    assert [item.start.date().isoformat() for item in occurrences] == ["2026-07-06"]


def test_recurrence_window_label_wording():
    assert recurrence_window_label("2026-08-01", None) == "from 01.08.2026"
    assert recurrence_window_label(None, "2026-08-31") == "until 31.08.2026"
    assert (
        recurrence_window_label("2026-08-01", "2026-08-31")
        == "01.08.2026 → 31.08.2026"
    )


# ---------------------------------------------------------------------------
# Monthly and yearly rules
# ---------------------------------------------------------------------------


def test_monthly_rule_normalizes_and_labels(tmp_path):
    """A monthly rule stores sorted day numbers and reads back as a label."""
    store = _store(tmp_path)
    store.add("rent", event_date=_local(2026, 7, 15))
    updated = store.update_recurrence_at(0, "monthly:15,1,15")
    assert updated is not None
    assert updated.recurrence == "monthly:1,15"
    assert updated.is_recurring() is True
    assert updated.recurrence_weekdays() == ()  # weekday toggles stay untouched
    assert recurrence_label(updated.recurrence) == "Monthly 1., 15."


def test_yearly_rule_normalizes_and_labels(tmp_path):
    """A yearly rule stores MM-DD pairs and reads back as a day.month label."""
    store = _store(tmp_path)
    store.add("birthday", event_date=_local(2026, 3, 15))
    updated = store.update_recurrence_at(0, "yearly:03-15")
    assert updated is not None
    assert updated.recurrence == "yearly:03-15"
    assert updated.is_recurring() is True
    assert recurrence_label(updated.recurrence) == "Yearly 15.03."


def test_monthly_occurrences_fire_once_a_month_at_the_template_time(tmp_path):
    """A monthly rule repeats the template's time of day on its day number."""
    store = _store(tmp_path)
    store.add("rent", event_date=_local(2026, 7, 15, 8, 30))
    store.update_recurrence_at(0, "monthly:15")
    occurrences = store.recurring_occurrences(
        _local(2026, 7, 1), _local(2026, 10, 31, 23, 59)
    )
    assert [item.start.date() for item in occurrences] == [
        date(2026, 7, 15),
        date(2026, 8, 15),
        date(2026, 9, 15),
        date(2026, 10, 15),
    ]
    assert all(item.start.hour == 8 and item.start.minute == 30 for item in occurrences)


def test_monthly_day_31_skips_shorter_months(tmp_path):
    """Day 31 simply does not fire in months that never reach it."""
    store = _store(tmp_path)
    store.add("payday", event_date=_local(2026, 1, 31))
    store.update_recurrence_at(0, "monthly:31")
    occurrences = store.recurring_occurrences(
        _local(2026, 1, 1), _local(2026, 4, 30, 23, 59)
    )
    assert [item.start.date() for item in occurrences] == [
        date(2026, 1, 31),
        date(2026, 3, 31),
    ]


def test_yearly_occurrences_fire_once_a_year(tmp_path):
    """A yearly rule fires on its month/day in every year of the window."""
    store = _store(tmp_path)
    store.add("birthday", event_date=_local(2026, 3, 15))
    store.update_recurrence_at(0, "yearly:03-15")
    occurrences = store.recurring_occurrences(
        _local(2026, 1, 1), _local(2029, 12, 31, 23, 59)
    )
    assert [item.start.date() for item in occurrences] == [
        date(2026, 3, 15),
        date(2027, 3, 15),
        date(2028, 3, 15),
        date(2029, 3, 15),
    ]


def test_monthly_rule_honours_the_optional_from_until_window(tmp_path):
    """The from/until bounds clip monthly rules exactly like weekly ones."""
    store = _store(tmp_path)
    store.add("rent", event_date=_local(2026, 7, 15))
    store.update_recurrence_at(0, "monthly:15")
    store.update_recurrence_window_at(0, "2026-08-01", "2026-09-30")
    occurrences = store.recurring_occurrences(
        _local(2026, 1, 1), _local(2026, 12, 31, 23, 59)
    )
    assert [item.start.date() for item in occurrences] == [
        date(2026, 8, 15),
        date(2026, 9, 15),
    ]


def test_unknown_recurrence_frequency_is_rejected(tmp_path):
    """Only weekly, monthly, and yearly rules may be written by this revision."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    with pytest.raises(ValueError):
        store.update_recurrence_at(0, "hourly:3")
    with pytest.raises(ValueError):
        store.update_recurrence_at(0, "monthly:32")
    with pytest.raises(ValueError):
        store.update_recurrence_at(0, "yearly:13-01")


def test_unreadable_future_rule_is_ignored_rather_than_crashing(tmp_path):
    """A rule form written by a newer checkout leaves the note non-recurring."""
    store = _store(tmp_path)
    store.add("standup", event_date=MONDAY)
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["current_notes"][0]["recurrence"] = "quarterly:Q1"
    store.path.write_text(json.dumps(document), encoding="utf-8")
    entry = store.read_entries_sorted()[0]
    assert entry.is_recurring() is False
    assert store.recurring_occurrences(MONDAY, MONDAY + timedelta(days=400)) == []
