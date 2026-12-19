"""Tests for test_notes_store: browse scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_browse_filter_none_preserved_through_prune_and_read(tmp_path):
    store = _store(tmp_path)
    project = store.add_project("alpha", (1, 2, 3))
    tag = store.add_tag("ship", (4, 5, 6))
    group = store.add_group("alpha")
    assert project is not None and tag is not None and group is not None
    store.write_browse_filters(
        BrowseFilterState(
            projects=[project.id, FILTER_NONE],
            groups=[group.id, FILTER_NONE],
            tags=[tag.id, FILTER_NONE],
        )
    )
    reloaded = store.read_browse_filters()
    assert FILTER_NONE in reloaded.projects
    assert FILTER_NONE in reloaded.groups
    assert FILTER_NONE in reloaded.tags




def test_browse_filter_none_not_pruned_when_entity_deleted(tmp_path):
    store = _store(tmp_path)
    project = store.add_project("alpha", (1, 2, 3))
    tag = store.add_tag("ship", (4, 5, 6))
    group = store.add_group("alpha")
    assert project and tag and group
    # Combine each real id with the FILTER_NONE sentinel and a stale ghost id.
    store.write_browse_filters(
        BrowseFilterState(
            projects=[project.id, "ghost-project", FILTER_NONE],
            groups=[group.id, "ghost-group", FILTER_NONE],
            tags=[tag.id, "ghost-tag", FILTER_NONE],
        )
    )
    assert store.remove_tag(tag.id) is True
    assert store.remove_group(group.id) is True
    reloaded = store.read_browse_filters()
    # Stale ghost ids are pruned; the removed real ids are dropped; the FILTER_NONE
    # sentinel is preserved in every dimension.
    assert reloaded.projects == [project.id, FILTER_NONE]
    assert reloaded.groups == [FILTER_NONE]
    assert reloaded.tags == [FILTER_NONE]




def test_browse_filter_none_passes_validation(tmp_path):
    store = _store(tmp_path)
    store.add_project("alpha", (1, 2, 3))
    store.add_tag("ship", (4, 5, 6))
    store.add_group("alpha")
    path = store.path
    document = json.loads(path.read_text(encoding="utf-8"))
    document["browse_filters"] = {
        "projects": [FILTER_NONE],
        "groups": [FILTER_NONE],
        "tags": [FILTER_NONE],
        "harness": [],
        "model": [],
        "effort": [],
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    # Re-opening must not raise on the FILTER_NONE sentinels.
    store2 = NotesStore(path=path, collection="current_notes")
    reloaded = store2.read_browse_filters()
    assert FILTER_NONE in reloaded.projects
    assert FILTER_NONE in reloaded.tags
    assert FILTER_NONE in reloaded.groups
