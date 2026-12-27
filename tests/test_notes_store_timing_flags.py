"""Public timing and flag mutations on a newer shared document."""

import json

import pytest

from src.notes.notes_store import NotesStore


def test_timing_and_flags_preserve_newer_fields(tmp_path):
    """Edit a shared note while preserving opaque metadata and coupled fields.
    Parameters: tmp_path - isolated store directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("meeting")
    data = json.loads(path.read_text())
    data["version"] = 99
    data["future"] = {"key": 42}
    data["current_notes"][0]["agent_variables"] = {"extra": "keep"}
    path.write_text(json.dumps(data))
    store = NotesStore(path=path, collection="current_notes")
    instant = "2030-07-12T10:00:00+00:00"
    assert store.update_schedule_at(0, "00:20:00").schedule_started_at
    assert store.update_schedule_at(0, None).schedule_started_at is None
    assert store.update_deadline_at(0, instant).deadline
    assert store.update_event_date_at(0, instant).deadline is None
    assert store.update_deadline_at(0, instant).deadline is None
    assert store.update_event_end_at(0, instant).event_end
    assert store.update_recurrence_at(0, [0, 4]).recurrence == "weekly:MO,FR"
    assert store.update_recurrence_window_at(0, "2030-07-01", None).recurrence_start == "2030-07-01"
    before = path.read_bytes()
    with pytest.raises(ValueError, match="after end"):
        store.update_recurrence_window_at(0, "2030-08-01", "2030-07-01")
    assert store.toggle_pin_at(1) is None
    assert path.read_bytes() == before
    assert not store.toggle_notification_at(0).notify
    assert store.update_notify_before_at(0, "00:10:00").notify
    assert store.toggle_pin_at(0).pinned
    assert store.toggle_benched_at(0).benched
    assert store.toggle_night_mode_at(0).night_mode
    assert store.toggle_cannot_one_agent_at(0).cannot_one_agent
    cleared = store.update_event_date_at(0, None)
    assert (cleared.recurrence, cleared.recurrence_start, cleared.event_end) == (None, None, None)
    saved = json.loads(path.read_text())
    assert saved["version"] == 99
    assert saved["future"] == {"key": 42}
    assert saved["current_notes"][0]["agent_variables"] == {"extra": "keep"}
    print(None)
