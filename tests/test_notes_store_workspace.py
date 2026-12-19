"""Tests for test_notes_store: workspace scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_workspace_filter_modes_round_trip_across_restart(tmp_path):
    """Ctrl+W view choices survive a new store on the same document."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")

    assert store.read_workspace_filter_modes() == {}
    store.write_workspace_filter_modes({2: False, 5: True})

    reloaded = NotesStore(path=path, collection="current_notes")
    assert reloaded.read_workspace_filter_modes() == {2: False, 5: True}
    document = json.loads(path.read_text(encoding="utf-8"))
    # The legacy project-id list key keeps its separate meaning untouched.
    assert document["workspace_filter_modes"] == {"2": False, "5": True}
    assert "workspace_filters" not in document or document["workspace_filters"] == {}




def test_workspace_filter_modes_clear_when_empty(tmp_path):
    """An empty mapping removes the additive key instead of leaving ``{}``."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.write_workspace_filter_modes({4: True})

    store.write_workspace_filter_modes({})

    document = json.loads(path.read_text(encoding="utf-8"))
    assert "workspace_filter_modes" not in document




def test_workspace_filter_mode_read_ignores_malformed_entries(tmp_path):
    """Bad keys or values cannot wedge startup and are never rewritten."""
    path = tmp_path / "notes.json"
    NotesStore(path=path, collection="current_notes").add("keep")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["workspace_filter_modes"] = {
        "3": True,
        "0": False,
        "11": True,
        "x": True,
        "4": "yes",
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    store = NotesStore(path=path, collection="current_notes")

    assert store.read_workspace_filter_modes() == {3: True}
