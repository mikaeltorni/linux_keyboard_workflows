"""Tests for test_notes_store: duplicate scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_duplicate_at_appends_fresh_clone_preserving_metadata(tmp_path):
    store = _store(tmp_path)
    store.add("a")
    store.add("b")  # newest -> index 0
    clone = store.duplicate_at(0)
    assert clone is not None
    assert clone.text == "b"
    entries = store.read_entries_sorted()
    # The clone is a distinct note appended alongside the original: size grows by 1
    # and the "b" text now appears twice under two different stable ids.
    assert len(entries) == 3
    b_entries = [e for e in entries if e.text == "b"]
    assert len(b_entries) == 2
    assert len({e.id for e in b_entries}) == 2
    assert clone.id in {e.id for e in b_entries}




def test_duplicate_at_copies_daily_flag_but_resets_daily_done(tmp_path):
    store = _store(tmp_path)
    from datetime import datetime, timezone
    store.add("daily task", daily=True)
    target = store.read_entries_sorted()[0]
    store.mark_daily_done(target.id, True)
    assert store.read_entries_sorted()[0].is_daily_done() is True
    clone = store.duplicate_at(0)
    assert clone is not None
    assert clone.daily is True
    # A duplicated daily task starts the day undone.
    assert clone.daily_done_at is None
    assert clone.is_daily_done() is False




def test_duplicate_at_out_of_range_is_noop(tmp_path):
    store = _store(tmp_path)
    store.add("only")
    assert store.duplicate_at(5) is None
    assert store.duplicate_at(-1) is None
    assert store.read_newest_first() == ["only"]




def test_duplicate_at_places_clone_next_to_source_not_at_top(tmp_path):
    # The clone must sit immediately after the original in the display order
    # rather than floating to the top under the recency tie-break (the clone is
    # otherwise identical to its source, so a fresh created_at would sort newest).
    store = _store(tmp_path)
    store.add("alpha")
    store.add("beta")
    store.add("gamma")  # newest -> display index 0
    # Duplicate the oldest note ("gamma", display index 2): clone lands right
    # below it, not at the head of the list.
    store.duplicate_at(2)
    assert store.read_newest_first() == ["gamma", "beta", "alpha", "alpha"]
    # Duplicate the newest ("gamma" is now duplicated at index 0): the new clone
    # sits beside the original at the top instead of below it.
    store.duplicate_at(0)
    assert store.read_newest_first() == ["gamma", "gamma", "beta", "alpha", "alpha"]




def test_duplicate_at_stays_schema_valid_when_source_could_carry_blocked_link(tmp_path):
    # Guard the docstring contract: a duplicate must NOT copy ``blocked_on``
    # even for a note that is part of a chain, because the shared-store
    # validator rejects a non-None ``blocked_on`` outside ``blocked_notes`` and
    # duplicates are written back into a non-blocked collection. Carry it and
    # the document would raise ValueError on the next load.
    notes_path = tmp_path / "notes.json"
    store = NotesStore(path=notes_path, collection="current_notes")
    store.add("parent task")
    store.add("child task")
    entries = {e.text: e for e in store.read_entries_sorted()}
    assert chain_note_after(entries["child task"].id, entries["parent task"].id, notes_path=notes_path)
    blocked = NotesStore(path=notes_path, collection="blocked_notes")
    child = blocked.read_entries_sorted()[0]
    assert child.blocked_on is not None
    # Duplicate the blocked child (it is the only entry in blocked_notes, index 0).
    clone = blocked.duplicate_at(0)
    assert clone is not None
    assert clone.blocked_on is None
    # Reload the whole document from disk: must not raise, proving the clone
    # did not carry a forbidden ``blocked_on`` into a freshly written entry.
    reloaded = NotesStore(path=notes_path, collection="blocked_notes")
    reloaded_entries = reloaded.read_entries_sorted()
    assert len(reloaded_entries) == 2
    # Original link is preserved; the clone is unlinked and schema-valid.
    linked = [e for e in reloaded_entries if e.blocked_on is not None]
    unlinked = [e for e in reloaded_entries if e.blocked_on is None]
    assert len(linked) == 1 and linked[0].blocked_on == child.blocked_on
    assert len(unlinked) == 1 and unlinked[0].text == "child task"
