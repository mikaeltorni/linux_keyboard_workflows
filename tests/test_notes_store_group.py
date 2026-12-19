"""Tests for test_notes_store: group scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_group_crud_and_membership(tmp_path):
    store = _store(tmp_path)
    pa = store.add_project("alpha", (1, 2, 3))
    pb = store.add_project("beta", (4, 5, 6))
    assert pa is not None and pb is not None

    group = store.add_group("work")
    assert group is not None
    assert group.name == "work"
    assert group.project_ids == []

    updated = store.toggle_group_project(group.id, pa.id)
    assert updated is not None
    assert updated.project_ids == [pa.id]

    renamed = store.update_group(group.id, name="focus")
    assert renamed is not None
    assert renamed.name == "focus"
    assert renamed.project_ids == [pa.id]

    groups = store.read_groups()
    assert len(groups) == 1
    assert groups[0].id == group.id
    assert groups[0].project_ids == [pa.id]

    assert store.remove_group(group.id) is True
    assert store.read_groups() == []




def test_group_filter_predicate_keeps_matching_project_notes(tmp_path):
    store = _store(tmp_path)
    pa = store.add_project("alpha", (1, 2, 3))
    pb = store.add_project("beta", (4, 5, 6))
    assert pa is not None and pb is not None

    group = store.add_group("alpha-only")
    assert group is not None
    store.toggle_group_project(group.id, pa.id)

    store.add("note-a", project=pa.id)
    store.add("note-b", project=pb.id)
    store.add("note-u")

    groups = store.read_groups()
    assert len(groups) == 1
    assert groups[0].project_ids == [pa.id]

    allowed = {pa.id}
    visible = [
        entry
        for entry in store.read_entries_sorted()
        if entry.project is not None and entry.project in allowed
    ]
    assert [entry.text for entry in visible] == ["note-a"]
