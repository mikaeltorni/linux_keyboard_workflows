"""Tests for test_notes_store: set scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_set_project_hidden_persists_flag(tmp_path):
    store = _store(tmp_path)
    alpha = store.add_project("alpha", (10, 20, 30))
    updated = store.set_project_hidden(alpha.id, True)
    assert updated is not None
    assert updated.hidden is True
    assert store.read_projects()[0].hidden is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["projects"][0]["hidden"] is True
    restored = store.set_project_hidden(alpha.id, False)
    assert restored.hidden is False
    assert "hidden" not in store.read_projects()[0].as_dict()




def test_set_priority_persists_and_sorts_high_medium_low_then_unset(tmp_path):
    store = _store(tmp_path)
    store.add("plain")
    store.add("low note")
    store.add("high note")
    store.add("medium note")
    for text, priority in (
        ("low note", "low"),
        ("high note", "high"),
        ("medium note", "medium"),
    ):
        index = next(
            i for i, entry in enumerate(store.read_entries_sorted()) if entry.text == text
        )
        store.set_priority_at(index, priority)

    assert store.read_newest_first() == ["high note", "medium note", "low note", "plain"]
    # A fresh store sees the persisted priorities.
    reloaded = NotesStore(path=store.path, collection="current_notes").read_entries_sorted()
    assert [entry.priority for entry in reloaded] == ["high", "medium", "low", None]




def test_set_chronotype_persists_and_can_be_cleared(tmp_path):
    store = _store(tmp_path)
    store.add("deep work")

    assert store.set_chronotype_at(0, "morning").chronotype == "morning"
    assert _store(tmp_path).read_entries_sorted()[0].chronotype == "morning"
    # Re-banding is free: it is a preference, not a schedule.
    assert store.set_chronotype_at(0, "night").chronotype == "night"
    assert store.set_chronotype_at(0, None).chronotype is None
    assert _store(tmp_path).read_entries_sorted()[0].chronotype is None




def test_set_dispatch_skills_persists_selection(tmp_path):
    """The multi-select skill dispatch picker persists its selection."""
    store = _store(tmp_path)
    store.add("optimize the readme")
    updated = store.set_dispatch_skills_at(0, ["github-seo-outreach", "refactoring"])
    assert updated is not None
    assert updated.dispatch_skills == ["github-seo-outreach", "refactoring"]
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["current_notes"][0]["dispatch_skills"] == [
        "github-seo-outreach",
        "refactoring",
    ]




def test_set_dispatch_skills_deduplicates_and_keeps_order(tmp_path):
    """A repeated pick collapses to one entry without reordering the rest."""
    store = _store(tmp_path)
    store.add("note")
    updated = store.set_dispatch_skills_at(0, ["seo", "refactoring", "seo", " "])
    assert updated is not None
    assert updated.dispatch_skills == ["seo", "refactoring"]




def test_set_dispatch_skills_clears_with_empty_selection(tmp_path):
    """Unchecking every skill removes the dispatch metadata from the note."""
    store = _store(tmp_path)
    store.add("note")
    store.set_dispatch_skills_at(0, ["seo"])
    updated = store.set_dispatch_skills_at(0, [])
    assert updated is not None
    assert updated.dispatch_skills == []




def test_set_dispatch_skills_out_of_range_returns_none(tmp_path):
    """An out-of-range index is a no-op, matching the other note mutators."""
    store = _store(tmp_path)
    assert store.set_dispatch_skills_at(3, ["seo"]) is None
