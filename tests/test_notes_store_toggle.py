"""Tests for test_notes_store: toggle scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_toggle_night_mode_round_trips(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].night_mode is False
    toggled = store.toggle_night_mode_at(0)
    assert toggled.night_mode is True
    assert store.read_entries_sorted()[0].night_mode is True
    # Toggling again returns to False.
    assert store.toggle_night_mode_at(0).night_mode is False




def test_toggle_bench_round_trips_and_persists(tmp_path):
    """Toggle flips bench, persists across reload, and a second toggle clears it."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="in_progress_notes")
    store.add("ship it")

    toggled = store.toggle_benched_at(0)
    assert toggled is not None
    assert toggled.benched is True
    assert store.read_entries_sorted()[0].benched is True
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["in_progress_notes"][0]["benched"] is True

    reopened = NotesStore(path=path, collection="in_progress_notes")
    assert reopened.read_entries_sorted()[0].benched is True
    assert reopened.toggle_benched_at(0).benched is False
    assert reopened.read_entries_sorted()[0].benched is False




def test_toggle_bench_out_of_range_returns_none(tmp_path):
    """An index past the end of the collection is a no-op, not a crash."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")
    assert store.toggle_benched_at(0) is None




def test_toggle_bench_keeps_collection_and_unknown_fields(tmp_path):
    """Benching never moves the note or drops fields written by other checkouts."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="in_progress_notes")
    store.add("ship it")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["in_progress_notes"][0]["future_field"] = "keep me"
    document["unknown_top_level"] = {"a": 1}
    path.write_text(json.dumps(document), encoding="utf-8")

    store.toggle_benched_at(0)

    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["in_progress_notes"][0]["future_field"] == "keep me"
    assert document["in_progress_notes"][0]["benched"] is True
    assert document["unknown_top_level"] == {"a": 1}
    assert len(document["in_progress_notes"]) == 1




def test_toggle_pin_round_trips_and_persists(tmp_path):
    """Toggle flips pin, persists across reload, and a second toggle clears it."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("ship it")
    assert store.read_entries_sorted()[0].pinned is False

    toggled = store.toggle_pin_at(0)
    assert toggled is not None
    assert toggled.pinned is True
    assert store.read_entries_sorted()[0].pinned is True
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["current_notes"][0]["pinned"] is True

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_entries_sorted()[0].pinned is True
    assert reopened.toggle_pin_at(0).pinned is False
    assert reopened.read_entries_sorted()[0].pinned is False
