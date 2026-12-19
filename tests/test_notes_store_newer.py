"""Tests for test_notes_store: newer scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_newer_notes_document_with_extra_fields_loads_losslessly(tmp_path):
    """A newer worktree's additive fields survive an older-store update."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep this note")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 22
    document["workspace_filters"] = {"0": ["project-alpha"]}
    document["new_workspace_context"] = {"desktop": 0, "label": "coding"}
    document["current_notes"][0]["agent_variables"] = {"provider": "local"}
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")

    assert reopened.read_entries_sorted()[0].text == "keep this note"
    reopened.update_text_at(0, "updated note")
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["version"] == 23
    assert persisted["workspace_filters"] == {"0": ["project-alpha"]}
    assert persisted["new_workspace_context"] == {"desktop": 0, "label": "coding"}
    assert persisted["current_notes"][0]["agent_variables"] == {"provider": "local"}




def test_newer_document_preserves_workspace_filter_modes_losslessly(tmp_path):
    """Older stores leave the additive field and opaque version intact."""
    path = tmp_path / "notes.json"
    NotesStore(path=path, collection="current_notes").add("keep")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 99
    document["workspace_filter_modes"] = {"7": True}
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_workspace_filter_modes() == {7: True}
    reopened.update_text_at(0, "updated note")

    persisted = json.loads(path.read_text(encoding="utf-8"))
    # Version metadata stays opaque: a newer revision is never downgraded.
    assert persisted["version"] == 99
    assert persisted["workspace_filter_modes"] == {"7": True}




def test_newer_document_with_night_mode_field_preserved_by_older_store(tmp_path):
    """An additive night_mode field from a newer checkout is kept on update."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("keep this note")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 22
    document["current_notes"][0]["night_mode"] = True
    path.write_text(json.dumps(document), encoding="utf-8")

    reopened = NotesStore(path=path, collection="current_notes")
    assert reopened.read_entries_sorted()[0].night_mode is True
    reopened.update_text_at(0, "updated note")
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["current_notes"][0]["night_mode"] is True
