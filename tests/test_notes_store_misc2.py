"""Tests for test_notes_store: misc2 scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_events_sort_after_deadlines_before_undated(tmp_path):
    # Within one priority band (here: unprioritized) a deadline leads, then an
    # event by its date, then a plain undated note. Master keeps priority as the
    # primary sort group, so this fixes all three notes to the same band.
    store = _store(tmp_path)
    store.add("undated")
    store.add("event", event_date="2030-06-01T00:00:00+00:00")
    store.add("deadline", deadline="2030-03-01T12:00:00+00:00")
    entries = store.read_entries_sorted()
    assert entries[0].text == "deadline"
    assert entries[1].text == "event"
    assert entries[2].text == "undated"




def test_format_in_progress_notification_body_trims_and_handles_blank():
    assert format_in_progress_notification_body("  ship it  ") == "ship it"
    assert format_in_progress_notification_body("   ") == "(empty)"




def test_wrap_corner_notification_text_breaks_long_lines_for_yellow_toast():
    from src.notes.workflow_notifier import (
        CORNER_NOTIFICATION_MAX_LINE_CHARS,
        wrap_corner_notification_text,
    )

    wrapped = wrap_corner_notification_text(" ".join(["ship"] * 25))
    assert len(wrapped.splitlines()) > 1
    assert all(
        len(line) <= CORNER_NOTIFICATION_MAX_LINE_CHARS for line in wrapped.splitlines()
    )




def test_format_done_notification_body_includes_default_width_gauge_when_tagged(
    tmp_path,
):
    completion = ProjectCompletion(
        project_id="p1",
        name="Alpha",
        color=(10, 20, 30),
        done=2,
        total=5,
    )
    body = format_done_notification_body(_stored_note(tmp_path, "finish docs"), completion)
    gauge = format_progress_bar(completion.percent)
    assert len(gauge) == 8
    assert set(gauge) <= {"█", "░"}
    assert "finish docs" in body
    assert f"{gauge} {completion.percent}% {completion.done}/{completion.total}" in body




def test_format_done_notification_body_omits_gauge_when_untagged(tmp_path):
    body = format_done_notification_body(_stored_note(tmp_path, "solo task"), None)
    assert "solo task" in body
    assert "█" not in body
    assert "░" not in body




def test_chained_schedule_stays_frozen_until_parent_is_released(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent")
    todo.add("child", schedule_duration="00:00:01")
    entries = {entry.text: entry for entry in todo.read_entries_sorted()}

    assert chain_note_after(entries["child"].id, entries["parent"].id, notes_path=path)
    blocked = NotesStore(path=path, collection="blocked_notes").read_entries_sorted()[0]
    assert blocked.schedule_started_at is None
    assert blocked.schedule_due_at() is None

    parent_index = next(i for i, entry in enumerate(todo.read_entries_sorted()) if entry.id == entries["parent"].id)
    todo.move_at_to(parent_index, "done_notes")
    released = next(entry for entry in todo.read_entries_sorted() if entry.text == "child")
    assert released.schedule_started_at is not None
    assert released.schedule_due_at() is not None




def test_schedule_is_cleared_when_a_move_consumes_it(tmp_path):
    store = _store(tmp_path)
    store.add("scheduled", schedule_duration="00:00:01")

    moved = store.move_at_to(0, "in_progress_notes", clear_schedule=True)

    assert moved is not None
    assert moved.schedule_duration is None
    assert moved.schedule_started_at is None




def test_clear_schedule_at_nulls_fields_in_place(tmp_path):
    store = _store(tmp_path)
    store.add("scheduled", schedule_duration="00:00:01")

    cleared = store.clear_schedule_at(0)

    assert cleared is not None
    assert cleared.schedule_duration is None
    assert cleared.schedule_started_at is None
    assert cleared.text == "scheduled"
    persisted = store.read_entries_sorted()[0]
    assert persisted.schedule_duration is None
    assert persisted.schedule_started_at is None




def test_marking_parent_done_releases_only_direct_children(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("a root")
    todo.add("b middle")
    todo.add("c leaf")
    entries = {e.text: e for e in todo.read_entries_sorted()}
    assert chain_note_after(entries["b middle"].id, entries["a root"].id, notes_path=path) is True
    assert chain_note_after(entries["c leaf"].id, entries["b middle"].id, notes_path=path) is True

    a_index = next(
        i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "a root"
    )
    todo.move_at_to(a_index, "done_notes")

    # b is freed back into the todo list with its link cleared…
    freed = {e.text: e for e in todo.read_entries_sorted()}
    assert "b middle" in freed
    assert freed["b middle"].blocked_on is None
    # …while the grandchild stays chained to b.
    blocked = NotesStore(path=path, collection="blocked_notes").read_entries_sorted()
    assert [e.text for e in blocked] == ["c leaf"]
    assert blocked[0].blocked_on == entries["b middle"].id




def test_deleting_parent_releases_chained_children(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")
    assert chain_note_after(child.id, parent.id, notes_path=path) is True

    parent_index = next(
        i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "parent task"
    )
    assert todo.remove_at(parent_index) == "parent task"

    freed = todo.read_entries_sorted()
    assert [e.text for e in freed] == ["child task"]
    assert freed[0].blocked_on is None
    assert NotesStore(path=path, collection="blocked_notes").read_entries_sorted() == []




def test_moving_chained_note_out_of_blocked_clears_link(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")
    assert chain_note_after(child.id, parent.id, notes_path=path) is True

    blocked = NotesStore(path=path, collection="blocked_notes")
    blocked.move_at_to(0, "current_notes")

    unchained = next(e for e in todo.read_entries_sorted() if e.text == "child task")
    assert unchained.blocked_on is None
    # Completing the old parent later must not resurrect or move anything.
    parent_index = next(
        i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "parent task"
    )
    todo.move_at_to(parent_index, "done_notes")
    assert [e.text for e in todo.read_entries_sorted()] == ["child task"]




def test_scheduled_collection_round_trips_through_move(tmp_path):
    """Notes move into and out of ``scheduled_notes`` with their timer intact."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("timed", schedule_duration="00:30:00")
    scheduled = NotesStore(path=path, collection="scheduled_notes")
    assert scheduled.read_entries_sorted() == []

    moved = store.move_at_to(0, "scheduled_notes")

    assert moved is not None and moved.schedule_duration == "00:30:00"
    assert store.read_entries_sorted() == []
    assert scheduled.read_entries_sorted()[0].text == "timed"
    back = scheduled.move_at_to(0, "current_notes")
    assert back is not None and back.schedule_duration == "00:30:00"




def test_agent_task_is_additive_and_preserved_for_older_documents(tmp_path):
    """Documents written before agent_task existed still load; field defaults None."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    store.add("legacy task")
    path = tmp_path / "notes.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    for value in document["in_progress_notes"]:
        value.pop("agent_task", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    reloaded = NotesStore(path=path, collection="in_progress_notes")
    assert reloaded.read_entries_sorted()[0].agent_task is None




def test_current_chronotype_covers_every_hour_of_the_day():
    """The bands tile the clock, so every hour resolves to exactly one band."""
    assert [current_chronotype(_local(hour)) for hour in (6, 13, 19, 23, 2)] == [
        "morning",
        "midday",
        "night",
        "night",
        "night",
    ]
    assert {current_chronotype(_local(hour)) for hour in range(24)} == set(CHRONOTYPES)




def test_chronotype_absent_from_older_documents_reads_as_anytime(tmp_path):
    """Notes written before the field existed must load, not crash."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("legacy")
    document = json.loads(path.read_text(encoding="utf-8"))
    for value in document["current_notes"]:
        value.pop("chronotype", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    assert NotesStore(path=path, collection="current_notes").read_entries_sorted()[
        0
    ].chronotype is None




def test_chronotype_sort_flag_defaults_to_off_and_round_trips(tmp_path):
    store = _store(tmp_path)
    assert store.read_chronotype_sort() is False
    store.write_chronotype_sort(True)
    assert store.read_chronotype_sort() is True
    assert _store(tmp_path).read_chronotype_sort() is True
    store.write_chronotype_sort(False)
    assert _store(tmp_path).read_chronotype_sort() is False




def test_chronotype_sort_flag_tolerates_a_corrupt_value(tmp_path):
    store = _store(tmp_path)
    store.write_chronotype_sort(True)
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["chronotype_sort"] = "yes"
    store.path.write_text(json.dumps(document), encoding="utf-8")
    assert _store(tmp_path).read_chronotype_sort() is False




def test_bench_reveal_flag_defaults_to_hidden_and_round_trips(tmp_path):
    store = _store(tmp_path)
    assert store.read_bench_revealed() is False
    store.write_bench_revealed(True)
    assert store.read_bench_revealed() is True
    assert _store(tmp_path).read_bench_revealed() is True
    store.write_bench_revealed(False)
    assert _store(tmp_path).read_bench_revealed() is False




def test_bench_reveal_flag_tolerates_a_corrupt_value(tmp_path):
    store = _store(tmp_path)
    store.write_bench_revealed(True)
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["bench_revealed"] = "yes"
    store.path.write_text(json.dumps(document), encoding="utf-8")
    assert _store(tmp_path).read_bench_revealed() is False




def test_default_dispatch_skills_is_empty(tmp_path):
    """Notes carry no dispatch skills until the picker assigns them."""
    store = _store(tmp_path)
    store.add("plain note")
    assert store.read_entries_sorted()[0].dispatch_skills == []




def test_dispatch_skills_absent_in_older_documents_load(tmp_path):
    """Documents written before this field still load (purely additive)."""
    store = _store(tmp_path)
    store.add("note")
    path = tmp_path / "notes.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["current_notes"][0].pop("dispatch_skills", None)
    path.write_text(json.dumps(document), encoding="utf-8")
    assert store.read_entries_sorted()[0].dispatch_skills == []
