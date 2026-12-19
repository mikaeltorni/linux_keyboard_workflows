"""Tests for test_notes_store: add scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_add_is_newest_first(tmp_path):
    store = _store(tmp_path)
    store.add("first")
    store.add("second")
    store.add("third")
    assert store.read_newest_first() == ["third", "second", "first"]




def test_add_persists_to_disk(tmp_path):
    path = tmp_path / "notes.json"
    NotesStore(path=path, collection="current_notes").add("remember this")
    # A fresh store instance must see the persisted note.
    assert NotesStore(path=path, collection="current_notes").read_newest_first() == ["remember this"]




def test_add_persists_compose_metadata_atomically(tmp_path):
    store = _store(tmp_path)

    store.add(
        "scheduled work",
        deadline="2030-01-02T03:04:00+00:00",
        notify=False,
        priority="medium",
    )

    entry = store.read_entries_sorted()[0]
    assert entry.deadline == "2030-01-02T03:04+00:00"
    assert entry.notify is False
    assert entry.priority == "medium"




def test_add_persists_night_mode_flag(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("ship it", night_mode=True)
    entry = store.read_entries_sorted()[0]
    assert entry.night_mode is True
    document = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert document["current_notes"][0]["night_mode"] is True



def test_add_persists_agent_config_and_round_trips(tmp_path):
    store = _store(tmp_path)
    store.add("ship it", agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high")
    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == "gpt-6-astra"
    assert entry.agent_effort == "high"
    document = json.loads(store.path.read_text(encoding="utf-8"))
    assert document["current_notes"][0]["agent_harness"] == "ca"
    # Defaults omit the agent fields when not requested.
    store.add("plain")
    plain = next(e for e in store.read_entries_sorted() if e.text == "plain")
    assert plain.agent_harness is None
    assert plain.agent_model is None
    assert plain.agent_effort is None




def test_add_accepts_external_stable_id_without_changing_boolean_contract(tmp_path):
    """External launchers can link a note while normal callers still get bools."""
    store = NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes")

    assert store.add("linked task", note_id="terminal-note-1") is True
    assert store.read_entries_sorted()[0].id == "terminal-note-1"
    assert store.add("   ", note_id="ignored") is False




# -- Event date / events / scheduled tasks -----------------------------------


def test_add_persists_event_date(tmp_path):
    store = _store(tmp_path)
    store.add("dentist", event_date="2030-03-15T08:00:00+00:00")
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is not None
    assert entry.event_date.startswith("2030-03-15T08:00")
    assert entry.is_event() is True
    assert entry.notify_before is None
