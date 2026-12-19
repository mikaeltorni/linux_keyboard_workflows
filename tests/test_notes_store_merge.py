"""Tests for test_notes_store: merge scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_merge_projects_reassigns_notes_groups_and_filters(tmp_path):
    """merge_projects moves every source ref onto destination then drops source."""
    store = _store(tmp_path)
    source = store.add_project("source", (1, 2, 3))
    dest = store.add_project("dest", (4, 5, 6))
    other = store.add_project("other", (7, 8, 9))
    assert source is not None and dest is not None and other is not None
    store.add("tagged source")
    store.add("tagged dest")
    store.add("tagged other")

    def index_of(text: str) -> int:
        return next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )

    store.set_project_at(index_of("tagged source"), source.id)
    store.set_project_at(index_of("tagged dest"), dest.id)
    store.set_project_at(index_of("tagged other"), other.id)
    group = store.add_group("bundle")
    assert group is not None
    store.toggle_group_project(group.id, source.id)
    store.toggle_group_project(group.id, dest.id)
    store.toggle_group_project(group.id, other.id)
    store.write_browse_filters(
        BrowseFilterState(projects=[source.id, dest.id, other.id])
    )
    store.write_workspace_filter(1, {source.id, other.id, FILTER_NONE})

    assert store.merge_projects(source.id, dest.id) is True
    assert [entry.name for entry in store.read_projects()] == ["dest", "other"]
    notes = {entry.text: entry.project for entry in store.read_entries_sorted()}
    assert notes["tagged source"] == dest.id
    assert notes["tagged dest"] == dest.id
    assert notes["tagged other"] == other.id
    remaining = store.read_groups()[0]
    # Source membership becomes dest; dest already present so no duplicate.
    assert remaining.project_ids == [dest.id, other.id]
    assert store.read_browse_filters().projects == [dest.id, other.id]
    assert store.read_workspace_filter(1) == {dest.id, other.id, FILTER_NONE}




def test_merge_projects_rewrites_all_collections(tmp_path):
    """Source project tags are rewritten across every note collection."""
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    source = active.add_project("from", (10, 20, 30))
    dest = active.add_project("to", (40, 50, 60))
    assert source is not None and dest is not None
    active.add("todo note")
    active.set_project_at(0, source.id)
    done = NotesStore(path=path, collection="done_notes", max_entries=200)
    done.add("done note")
    done.set_project_at(0, source.id)
    progress = NotesStore(path=path, collection="in_progress_notes")
    progress.add("wip note")
    progress.set_project_at(0, source.id)

    assert active.merge_projects(source.id, dest.id) is True
    assert active.read_entries_sorted()[0].project == dest.id
    assert done.read_entries_sorted()[0].project == dest.id
    assert progress.read_entries_sorted()[0].project == dest.id
    assert [p.name for p in active.read_projects()] == ["to"]




def test_merge_projects_rejects_self_and_missing_without_mutation(tmp_path):
    """Self-merge and unknown ids leave the document unchanged."""
    store = _store(tmp_path)
    source = store.add_project("alpha", (1, 2, 3))
    dest = store.add_project("beta", (4, 5, 6))
    assert source is not None and dest is not None
    store.add("note")
    store.set_project_at(0, source.id)
    store.write_browse_filters(BrowseFilterState(projects=[source.id]))
    before = (tmp_path / "notes.json").read_text(encoding="utf-8")

    assert store.merge_projects(source.id, source.id) is False
    assert store.merge_projects(source.id, "missing") is False
    assert store.merge_projects("missing", dest.id) is False
    assert store.merge_projects("gone", "also-gone") is False
    assert (tmp_path / "notes.json").read_text(encoding="utf-8") == before
    assert [p.name for p in store.read_projects()] == ["alpha", "beta"]
    assert store.read_entries_sorted()[0].project == source.id
    assert store.read_browse_filters().projects == [source.id]
