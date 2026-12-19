"""Tests for test_notes_store: tag scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_tag_slot_tie_breaks_after_project_slot(tmp_path):
    store = _store(tmp_path)
    project_a = store.add_project("projA", (1, 1, 1))
    project_b = store.add_project("projB", (2, 2, 2))
    tag_one = store.add_tag("one", (1, 1, 1))
    tag_two = store.add_tag("two", (2, 2, 2))
    tag_three = store.add_tag("three", (3, 3, 3))

    # Add in an order whose recency sort would NOT group by project/tag, so the
    # project-then-tag-slot ordering has to win on its own merits.
    store.add("alpha untagged")
    store.add("alpha tag two")
    store.add("beta untagged")
    store.add("alpha tag one")
    store.add("beta tag one")
    store.add("alpha tag three")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    def tag(text, *tags):
        store.set_tags_at(index_of(text), [t.id for t in tags])

    def project(text, proj):
        store.set_project_at(index_of(text), proj.id)

    project("alpha untagged", project_a)
    project("alpha tag two", project_a)
    project("alpha tag one", project_a)
    project("alpha tag three", project_a)
    project("beta untagged", project_b)
    project("beta tag one", project_b)

    tag("alpha tag two", tag_two)
    tag("alpha tag one", tag_one)
    tag("alpha tag three", tag_three)
    tag("beta tag one", tag_one)

    # Project slot groups first (alpha=1 before beta=2); within a project the
    # tagged notes lead, ordered by their lowest tag slot, and the untagged
    # note sits last — recency must not scatter them.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "alpha tag one",
        "alpha tag two",
        "alpha tag three",
        "alpha untagged",
        "beta tag one",
        "beta untagged",
    ]
