"""Tests for test_notes_store: done scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_done_and_used_ordering_ignore_pin(tmp_path):
    """Done and used collections keep append/recency order even if pin is set."""
    path = tmp_path / "notes.json"
    done = NotesStore(path=path, collection="done_notes")
    used = NotesStore(path=path, collection="used_notes")
    done.add("done first")
    done.add("done second")
    used.add("used older")
    used.add("used newer")

    document = json.loads(path.read_text(encoding="utf-8"))
    document["done_notes"][0]["pinned"] = True  # older done entry
    document["used_notes"][0]["pinned"] = True  # older used entry
    path.write_text(json.dumps(document), encoding="utf-8")

    # Done is newest-first (append order reversed); pin must not reorder.
    assert [e.text for e in done.read_entries_sorted()] == ["done second", "done first"]
    # Used is newest-first by created_at; pin must not reorder.
    assert [e.text for e in used.read_entries_sorted()] == ["used newer", "used older"]




def test_done_notes_show_most_recently_removed_first(tmp_path):
    # The done menu must show the most recently marked-done task at the top,
    # independent of each note's original creation time. Marking a long-standing
    # task done last must lift it above tasks finished earlier, so position is
    # governed only by when the note was *removed* into done, not by its age.
    path = tmp_path / "notes.json"
    _seed_active(
        path,
        [
            ("A old task", "2026-01-01T10:00:00+00:00"),
            ("B mid task", "2026-02-01T10:00:00+00:00"),
            ("C new task", "2026-06-01T10:00:00+00:00"),
        ],
    )
    active = NotesStore(path=path, collection="current_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=200)

    # Mark C (newest) done first, then A (oldest), then B (most recent).
    c_index = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "C new task"][0]
    active.move_at_to(c_index, "done_notes", target_cap=done.max_entries)
    a_index = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "A old task"][0]
    active.move_at_to(a_index, "done_notes", target_cap=done.max_entries)
    b_index = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "B mid task"][0]
    active.move_at_to(b_index, "done_notes", target_cap=done.max_entries)

    # The most recently removed note (B) leads; creation-date order (A, B, C)
    # must not override the moment each was added to the done menu.
    assert done.read_newest_first() == ["B mid task", "A old task", "C new task"]




def test_done_notes_newest_first_order_survives_reload(tmp_path):
    # The newest-first ordering is a property of how the done menu is read from
    # the persisted list, so a freshly-constructed store must read it identically
    # (most recently *removed* note at the top).
    path = tmp_path / "notes.json"
    _seed_active(
        path,
        [
            ("first added", "2026-01-01T10:00:00+00:00"),
            ("second added", "2026-05-01T10:00:00+00:00"),
        ],
    )
    active = NotesStore(path=path, collection="current_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=200)

    # Mark "first added" done first, then "second added" most recently.
    first_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "first added"][0]
    active.move_at_to(first_idx, "done_notes", target_cap=done.max_entries)
    second_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "second added"][0]
    active.move_at_to(second_idx, "done_notes", target_cap=done.max_entries)

    reloaded = NotesStore(path=path, collection="done_notes")
    # The most recently removed note ("second added") leads after reload.
    assert reloaded.read_newest_first() == ["second added", "first added"]




def test_done_notes_entry_at_index_matches_newest_first_order(tmp_path):
    # Editing / recovering a done note uses _entry_at, which must resolve an
    # index against the same newest-first order that read_entries_sorted shows.
    path = tmp_path / "notes.json"
    _seed_active(
        path,
        [
            ("x", "2026-01-01T10:00:00+00:00"),
            ("y", "2026-05-01T10:00:00+00:00"),
        ],
    )
    active = NotesStore(path=path, collection="current_notes")
    done = NotesStore(path=path, collection="done_notes", max_entries=200)

    # Mark x done first, then y most recently (so y is at the top of the menu).
    x_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "x"][0]
    active.move_at_to(x_idx, "done_notes", target_cap=done.max_entries)
    y_idx = [i for i, e in enumerate(active.read_entries_sorted()) if e.text == "y"][0]
    active.move_at_to(y_idx, "done_notes", target_cap=done.max_entries)

    entries = done.read_entries_sorted()
    # The in-memory index of each entry lines up with the displayed order.
    assert done._entry_at(done._read_document(), 0).id == entries[0].id
    assert done._entry_at(done._read_document(), 1).id == entries[1].id
    # Most recently removed ('y') leads; a creation-date sort would put 'x' first.
    assert entries[0].text == "y"
    assert entries[1].text == "x"
