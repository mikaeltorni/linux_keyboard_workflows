"""Tests for test_notes_store: unknown scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_unknown_project_fields_survive_label_edit(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("alpha", (10, 20, 30))
    # Simulate a sibling checkout writing a field this revision does not know.
    document = json.loads(path.read_text(encoding="utf-8"))
    document["projects"][0]["future_field"] = "keep-me"
    path.write_text(json.dumps(document), encoding="utf-8")
    reopened = NotesStore(path=path, collection="current_notes")
    reopened.update_project(project.id, name="alpha", color=(10, 20, 30), label="ACC")
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["projects"][0]["future_field"] == "keep-me"
    assert result["projects"][0]["label"] == "ACC"




def test_unknown_priority_is_rejected(tmp_path):
    store = _store(tmp_path)
    store.add("note")
    try:
        store.set_priority_at(0, "urgent")
    except ValueError:
        pass
    else:  # pragma: no cover - explicit validation assertion
        raise AssertionError("unknown priority must be rejected")
    assert store.set_priority_at(5, "high") is None




def test_unknown_chronotype_is_rejected_and_bad_index_returns_none(tmp_path):
    store = _store(tmp_path)
    store.add("task")
    with pytest.raises(ValueError):
        store.set_chronotype_at(0, "brunch")
    assert store.set_chronotype_at(7, "morning") is None




def test_unknown_dispatch_skills_type_is_rejected(tmp_path):
    """A malformed additive field fails validation instead of loading."""
    store = _store(tmp_path)
    store.add("note")
    path = tmp_path / "notes.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["current_notes"][0]["dispatch_skills"] = "seo"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError):
        store.read_entries_sorted()
