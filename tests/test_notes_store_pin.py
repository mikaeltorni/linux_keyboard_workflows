"""Tests for test_notes_store: pin scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_pin_sorts_above_higher_priority_and_sooner_deadline(tmp_path):
    """Pinned notes lead the active list regardless of priority or deadline."""
    store = _store(tmp_path)
    store.add("high unpinned")
    store.set_priority_at(0, "high")
    store.add("low pinned with later deadline")
    store.add("medium unpinned with sooner deadline")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.update_deadline_at(
        index_of("low pinned with later deadline"), "2030-12-01T12:00:00+00:00"
    )
    store.set_priority_at(index_of("low pinned with later deadline"), "low")
    store.update_deadline_at(
        index_of("medium unpinned with sooner deadline"), "2030-01-01T12:00:00+00:00"
    )
    store.set_priority_at(index_of("medium unpinned with sooner deadline"), "medium")
    store.toggle_pin_at(index_of("low pinned with later deadline"))

    # Without pin the order would be high → medium-sooner → low-later; pin
    # pulls the low note to the top while leaving relative unpinned order alone.
    assert store.read_newest_first() == [
        "low pinned with later deadline",
        "high unpinned",
        "medium unpinned with sooner deadline",
    ]




def test_pin_sort_applies_independently_per_active_collection(tmp_path):
    """Todo, in-progress, and blocked each pin-sort only within themselves."""
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    progress = NotesStore(path=path, collection="in_progress_notes")
    blocked = NotesStore(path=path, collection="blocked_notes")

    todo.add("todo high unpinned")
    todo.set_priority_at(0, "high")
    todo.add("todo low pinned")
    todo.set_priority_at(1, "low")
    todo.toggle_pin_at(
        next(i for i, e in enumerate(todo.read_entries_sorted()) if e.text == "todo low pinned")
    )

    progress.add("ip high unpinned")
    progress.set_priority_at(0, "high")
    progress.add("ip low pinned")
    progress.set_priority_at(1, "low")
    progress.toggle_pin_at(
        next(
            i
            for i, e in enumerate(progress.read_entries_sorted())
            if e.text == "ip low pinned"
        )
    )

    blocked.add("blocked high unpinned")
    blocked.set_priority_at(0, "high")
    blocked.add("blocked low pinned")
    blocked.set_priority_at(1, "low")
    blocked.toggle_pin_at(
        next(
            i
            for i, e in enumerate(blocked.read_entries_sorted())
            if e.text == "blocked low pinned"
        )
    )

    assert [e.text for e in todo.read_entries_sorted()] == [
        "todo low pinned",
        "todo high unpinned",
    ]
    assert [e.text for e in progress.read_entries_sorted()] == [
        "ip low pinned",
        "ip high unpinned",
    ]
    assert [e.text for e in blocked.read_entries_sorted()] == [
        "blocked low pinned",
        "blocked high unpinned",
    ]




def test_pin_and_unknown_fields_survive_reload_and_edit(tmp_path):
    """Pin plus unrelated unknown note fields round-trip through store writes."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep metadata")
    store.toggle_pin_at(0)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["future_top_level"] = {"keep": True}
    document["current_notes"][0]["future_note_field"] = "preserve me"
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_entries_sorted()[0].pinned is True
    reopened.update_text_at(0, "edited text")
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["future_top_level"] == {"keep": True}
    assert persisted["current_notes"][0]["pinned"] is True
    assert persisted["current_notes"][0]["future_note_field"] == "preserve me"
    assert persisted["current_notes"][0]["text"] == "edited text"
