"""Tests for test_notes_store: priority scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_priority_can_be_changed_and_cleared_any_time(tmp_path):
    store = _store(tmp_path)
    store.add("note")
    store.set_priority_at(0, "low")
    assert store.read_entries_sorted()[0].priority == "low"
    store.set_priority_at(0, "high")
    assert store.read_entries_sorted()[0].priority == "high"
    store.set_priority_at(0, None)
    assert store.read_entries_sorted()[0].priority is None




def test_priority_is_primary_group_and_deadlines_lead_their_band(tmp_path):
    store = _store(tmp_path)
    store.add("high undated")
    store.set_priority_at(0, "high")
    store.add("low with sooner deadline")
    store.add("plain with later deadline")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.update_deadline_at(index_of("plain with later deadline"), "2030-06-01T12:00:00+00:00")
    store.update_deadline_at(index_of("low with sooner deadline"), "2030-05-01T12:00:00+00:00")
    store.set_priority_at(index_of("low with sooner deadline"), "low")

    # Priority is the primary grouping: the high-priority undated note leads,
    # then the low-priority sooner deadline (top of the low band), then the
    # unprioritized later deadline. A low-priority deadline never outranks a
    # higher-priority note; it leads only within the low-priority band.
    assert store.read_newest_first() == [
        "high undated",
        "low with sooner deadline",
        "plain with later deadline",
    ]



def test_priority_respected_within_deadline_group(tmp_path):
    store = _store(tmp_path)
    store.add("high with later deadline")
    store.add("low with sooner deadline")
    store.add("high undated")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    # The low-priority note has the EARLIER deadline; under the old sort it
    # floated above the high-priority note. With priority-primary ordering it
    # drops to the top of the low-priority band, below the high-priority notes.
    store.update_deadline_at(index_of("low with sooner deadline"), "2030-05-01T12:00:00+00:00")
    store.set_priority_at(index_of("low with sooner deadline"), "low")
    store.update_deadline_at(index_of("high with later deadline"), "2030-06-01T12:00:00+00:00")
    store.set_priority_at(index_of("high with later deadline"), "high")
    store.set_priority_at(index_of("high undated"), "high")

    # Priority is the primary group: both high-priority notes lead, then the
    # low-priority (sooner) deadline at the top of the low band.
    assert store.read_newest_first() == [
        "high with later deadline",
        "high undated",
        "low with sooner deadline",
    ]




def test_priority_remains_primary_over_project_and_tag_slots(tmp_path):
    store = _store(tmp_path)
    project_a = store.add_project("projA", (1, 1, 1))
    project_b = store.add_project("projB", (2, 2, 2))
    tag_one = store.add_tag("one", (1, 1, 1))

    store.add("high in late project")
    store.add("low in early project")
    store.add("unprioritized early project tagged")

    def index_of(text):
        return [entry.text for entry in store.read_entries_sorted()].index(text)

    store.set_priority_at(index_of("high in late project"), "high")
    store.set_priority_at(index_of("low in early project"), "low")
    store.set_project_at(index_of("high in late project"), project_b.id)
    store.set_project_at(index_of("low in early project"), project_a.id)
    store.set_project_at(index_of("unprioritized early project tagged"), project_a.id)
    store.set_tags_at(index_of("unprioritized early project tagged"), [tag_one.id])

    # Priority bands dominate: the high-priority (late project) note leads all
    # others, and the low-priority (early project) note still outranks the
    # unprioritized one even though they share the earlier project slot.
    assert [entry.text for entry in store.read_entries_sorted()] == [
        "high in late project",
        "low in early project",
        "unprioritized early project tagged",
    ]
