"""Tests for test_notes_store: chain scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_chain_note_after_moves_child_into_blocked_with_link(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")

    assert chain_note_after(child.id, parent.id, notes_path=path) is True

    blocked = NotesStore(path=path, collection="blocked_notes")
    stored = blocked.read_entries_sorted()[0]
    assert stored.id == child.id
    assert stored.blocked_on == parent.id
    # The child left the todo list; the parent stays put and carries no link.
    assert [e.text for e in todo.read_entries_sorted()] == ["parent task"]
    assert todo.read_entries_sorted()[0].blocked_on is None




def test_chain_note_after_rejects_self_missing_and_cycles(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("parent task")
    todo.add("child task")
    parent = next(e for e in todo.read_entries_sorted() if e.text == "parent task")
    child = next(e for e in todo.read_entries_sorted() if e.text == "child task")

    assert chain_note_after(child.id, child.id, notes_path=path) is False
    assert chain_note_after("missing", parent.id, notes_path=path) is False
    assert chain_note_after(child.id, "missing", notes_path=path) is False
    assert chain_note_after(child.id, parent.id, notes_path=path) is True
    # Chaining the parent under its own (transitive) dependent is a cycle.
    assert chain_note_after(parent.id, child.id, notes_path=path) is False
    # Nothing changed: the parent is still an unchained todo note.
    assert [e.text for e in todo.read_entries_sorted()] == ["parent task"]




def test_chain_note_after_allows_multi_level_chains_onto_blocked_parents(tmp_path):
    path = tmp_path / "notes.json"
    todo = NotesStore(path=path, collection="current_notes")
    todo.add("a root")
    todo.add("b middle")
    todo.add("c leaf")
    entries = {e.text: e for e in todo.read_entries_sorted()}

    assert chain_note_after(entries["b middle"].id, entries["a root"].id, notes_path=path) is True
    # b now lives in blocked_notes, yet it must still accept dependents.
    assert chain_note_after(entries["c leaf"].id, entries["b middle"].id, notes_path=path) is True

    blocked = {e.text: e for e in NotesStore(path=path, collection="blocked_notes").read_entries_sorted()}
    assert blocked["b middle"].blocked_on == entries["a root"].id
    assert blocked["c leaf"].blocked_on == entries["b middle"].id
