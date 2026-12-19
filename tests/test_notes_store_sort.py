"""Tests for test_notes_store: sort scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_sort_by_last_edited_orders_newest_edit_first(tmp_path):
    """The F10 sort must float the most recently edited note to the top."""
    path = tmp_path / "notes.json"
    current = NotesStore(path=path, collection="current_notes")
    current.add("first")
    current.add("second")
    current.add("third")

    # Editing the oldest note must float it to the top of the sorted list.
    oldest = next(
        entry for entry in current.read_entries_sorted() if entry.text == "first"
    )
    assert current.update_text_by_id(oldest.id, "first edited") is not None

    ordered = sort_by_last_edited(current.read_entries_sorted())
    assert [note.text for note in ordered] == ["first edited", "third", "second"]




def test_sort_by_last_edited_falls_back_to_creation_time_for_unedited_notes(tmp_path):
    """Notes written before ``edited_at`` existed still sort by creation time."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("older")
    store.add("newer")
    document = json.loads(path.read_text(encoding="utf-8"))
    for value in document["current_notes"]:
        value.pop("edited_at", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    reloaded = NotesStore(path=path, collection="current_notes")
    ordered = sort_by_last_edited(reloaded.read_entries_sorted())
    assert [note.text for note in ordered] == ["newer", "older"]




def test_sort_by_chronotype_leads_with_the_current_band_then_walks_the_day(tmp_path):
    store = _store(tmp_path)
    for text in ("night task", "morning task", "anytime task", "midday task"):
        store.add(text)
    for text, band in (
        ("night task", "night"),
        ("morning task", "morning"),
        ("midday task", "midday"),
    ):
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_chronotype_at(index, band)

    ordered = sort_by_chronotype(store.read_entries_sorted(), _local(13))
    assert [entry.text for entry in ordered] == [
        "midday task",
        "night task",
        "morning task",
        "anytime task",
    ]




def test_sort_by_chronotype_keeps_the_incoming_order_inside_a_band(tmp_path):
    """The band is the only key term, so priority still leads its own band."""
    store = _store(tmp_path)
    store.add("low morning")
    store.add("high morning")
    for text, priority in (("low morning", "low"), ("high morning", "high")):
        index = next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )
        store.set_priority_at(index, priority)
        store.set_chronotype_at(index, "morning")

    ordered = sort_by_chronotype(store.read_entries_sorted(), _local(8))
    assert [entry.text for entry in ordered] == ["high morning", "low morning"]
