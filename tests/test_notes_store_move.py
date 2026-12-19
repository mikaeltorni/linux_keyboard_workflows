"""Tests for test_notes_store: move scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_move_agent_preset_reorders_catalog_without_losing_shared_data(tmp_path):
    """Preset reordering preserves notes and additive metadata in the shared JSON."""
    store = _store(tmp_path)
    store.add("keep this note")
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    second = store.add_agent_preset("ga", "grok-4.5", None)
    document = json.loads(store.path.read_text(encoding="utf-8"))
    document["future_top_level"] = {"keep": True}
    document["agent_presets"][1]["future_preset_field"] = "keep"
    store.path.write_text(json.dumps(document), encoding="utf-8")

    reordered = store.move_agent_preset(second.id, -1)

    assert [preset.id for preset in reordered] == [second.id, first.id]
    assert store.read_newest_first() == ["keep this note"]
    persisted = json.loads(store.path.read_text(encoding="utf-8"))
    assert persisted["future_top_level"] == {"keep": True}
    assert persisted["agent_presets"][0]["future_preset_field"] == "keep"




def test_move_at_to_preserves_metadata_and_stable_id(tmp_path):
    path = tmp_path / "notes.json"
    used = NotesStore(path=path, collection="used_notes")
    active = NotesStore(path=path, collection="current_notes")
    used.add(
        "recover me",
        deadline="2030-01-02T03:04:00+00:00",
        notify=False,
        priority="high",
    )
    original = used.read_entries_sorted()[0]

    moved = used.move_at_to(0, "current_notes")

    assert moved == original
    assert used.read_entries_sorted() == []
    assert active.read_entries_sorted() == [original]




def test_move_out_of_active_keeps_data_and_silences_bell(tmp_path):
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    used = NotesStore(path=path, collection="used_notes")
    active.add(
        "archive me",
        deadline="2030-01-02T03:04:00+00:00",
        notify=True,
        priority="high",
    )
    original = active.read_entries_sorted()[0]

    active.move_at_to(0, "used_notes")

    archived = used.read_entries_sorted()[0]
    # Everything survives the move except the bell, which switches off so
    # archived notes never alarm.
    assert archived.id == original.id
    assert archived.text == original.text
    assert archived.created_at == original.created_at
    assert archived.deadline == original.deadline
    assert archived.priority == original.priority
    assert archived.notify is False
    assert archived.notified_at is None




def test_move_at_to_applies_target_cap(tmp_path):
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    used = NotesStore(path=path, collection="used_notes", max_entries=2)
    used.add("a")
    used.add("b")
    active.add("c")

    active.move_at_to(0, "used_notes", target_cap=used.max_entries)

    # "a" (oldest) falls off once the moved note exceeds the cap.
    assert used.read_newest_first() == ["c", "b"]




def test_move_between_todo_in_progress_and_done_preserves_metadata(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    in_progress = NotesStore(path=path, collection="in_progress_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=50)
    project = todo.add_project("work", (10, 20, 30))
    assert project is not None
    todo.add(
        "ship feature",
        deadline="2030-06-01T12:00:00+00:00",
        priority="high",
        project=project.id,
        notify=True,
    )
    original = todo.read_entries_sorted()[0]

    promoted = todo.move_at_to(0, "in_progress_notes")
    assert promoted is not None
    assert promoted.id == original.id
    assert promoted.priority == "high"
    assert promoted.deadline == original.deadline
    assert promoted.project == project.id
    assert promoted.notify is True

    moved = in_progress.move_at_to(0, "done_notes", target_cap=done.max_entries)
    assert moved is not None
    stored = done.read_entries_sorted()[0]
    assert stored.priority == "high"
    assert stored.project == project.id
    assert stored.deadline == original.deadline
    assert stored.notify is False

    demoted = in_progress.add("retry", priority="low")
    assert demoted is True
    back = in_progress.move_at_to(0, "current_notes")
    assert back is not None
    assert back.text == "retry"
    assert back.priority == "low"
