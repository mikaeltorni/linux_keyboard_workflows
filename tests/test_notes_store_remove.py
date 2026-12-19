"""Tests for test_notes_store: remove scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_remove_tag_strips_definition_and_note_assignments(tmp_path):
    store = _store(tmp_path)
    store.add("one")
    store.add("two")
    tag = store.add_tag("test", (1, 2, 3))
    other = store.add_tag("keep", (4, 5, 6))
    store.set_tags_at(0, [tag.id, other.id])
    store.set_tags_at(1, [tag.id])

    assert store.remove_tag(tag.id) is True
    assert [entry.name for entry in store.read_tags()] == ["keep"]
    assert store.read_entries_sorted()[0].tags == [other.id]
    assert store.read_entries_sorted()[1].tags == []
    assert store.remove_tag("missing") is False




def test_remove_tag_prunes_browse_filters(tmp_path):
    store = _store(tmp_path)
    tag = store.add_tag("ship", (1, 2, 3))
    assert tag is not None
    store.write_browse_filters(BrowseFilterState(tags=[tag.id]))
    assert store.remove_tag(tag.id) is True
    assert store.read_browse_filters().tags == []




def test_remove_group_prunes_browse_filters(tmp_path):
    store = _store(tmp_path)
    group = store.add_group("alpha")
    assert group is not None
    store.write_browse_filters(BrowseFilterState(groups=[group.id]))
    assert store.remove_group(group.id) is True
    assert store.read_browse_filters().groups == []




def test_remove_project_strips_definition_note_and_group_refs(tmp_path):
    """remove_project drops the definition and cleans note/group references."""
    store = _store(tmp_path)
    gone = store.add_project("gone", (1, 2, 3))
    keep = store.add_project("keep", (4, 5, 6))
    assert gone is not None and keep is not None
    store.add("tagged gone")
    store.add("tagged keep")

    def index_of(text: str) -> int:
        return next(
            i
            for i, entry in enumerate(store.read_entries_sorted())
            if entry.text == text
        )

    store.set_project_at(index_of("tagged gone"), gone.id)
    store.set_project_at(index_of("tagged keep"), keep.id)
    group = store.add_group("bundle")
    assert group is not None
    store.toggle_group_project(group.id, gone.id)
    store.toggle_group_project(group.id, keep.id)

    assert store.remove_project(gone.id) is True
    assert [entry.name for entry in store.read_projects()] == ["keep"]
    notes = {entry.text: entry.project for entry in store.read_entries_sorted()}
    assert notes["tagged gone"] is None
    assert notes["tagged keep"] == keep.id
    remaining = store.read_groups()[0]
    assert remaining.project_ids == [keep.id]
    assert store.remove_project("missing") is False
    assert store.remove_project(gone.id) is False




def test_remove_project_prunes_browse_and_workspace_filters(tmp_path):
    """Deleted project ids leave browse and workspace filter selections."""
    store = _store(tmp_path)
    project = store.add_project("ship", (1, 2, 3))
    other = store.add_project("stay", (4, 5, 6))
    assert project is not None and other is not None
    store.write_browse_filters(BrowseFilterState(projects=[project.id, other.id]))
    store.write_workspace_filter(1, {project.id, other.id, FILTER_NONE})

    assert store.remove_project(project.id) is True
    assert store.read_browse_filters().projects == [other.id]
    assert store.read_workspace_filter(1) == {other.id, FILTER_NONE}




def test_remove_project_strips_all_collections(tmp_path):
    """Project tags are cleared across every note collection in the document."""
    path = tmp_path / "notes.json"
    active = NotesStore(path=path, collection="current_notes")
    project = active.add_project("alpha", (10, 20, 30))
    assert project is not None
    active.add("todo note")
    active.set_project_at(0, project.id)
    done = NotesStore(path=path, collection="done_notes", max_entries=200)
    done.add("done note")
    done.set_project_at(0, project.id)
    progress = NotesStore(path=path, collection="in_progress_notes")
    progress.add("wip note")
    progress.set_project_at(0, project.id)

    assert active.remove_project(project.id) is True
    assert active.read_entries_sorted()[0].project is None
    assert done.read_entries_sorted()[0].project is None
    assert progress.read_entries_sorted()[0].project is None




def test_remove_at_returns_and_deletes_by_newest_first_index(tmp_path):
    store = _store(tmp_path)
    store.add("a")  # oldest
    store.add("b")
    store.add("c")  # newest -> index 0
    removed = store.remove_at(1)  # "b"
    assert removed == "b"
    assert store.read_newest_first() == ["c", "a"]


def test_remove_at_out_of_range_is_noop(tmp_path):
    store = _store(tmp_path)
    store.add("only")
    assert store.remove_at(5) is None
    assert store.remove_at(-1) is None
    assert store.read_newest_first() == ["only"]
