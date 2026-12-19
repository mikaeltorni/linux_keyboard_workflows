"""Tests for test_notes_store: version scenarios (moved from tests/test_notes_store.py)."""

from tests.test_notes_store_support import *  # noqa: F401,F403
from tests.test_notes_store_support import _local, _seed_active, _store, _stored_note  # noqa: F401



def test_version_eleven_json_migrates_to_twelve_with_agent_fields(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "send to agent",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": "medium",
        "project": None,
        "event_date": None,
        "notify_before": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
    }
    path.write_text(
        json.dumps(
            {
                "version": 11,
                "current_notes": [note],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_entries_sorted()[0].agent_harness is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["agent_harness"] is None
    assert document["current_notes"][0]["agent_model"] is None
    assert document["current_notes"][0]["agent_effort"] is None




def test_version_fourteen_json_migrates_to_fifteen_with_browse_filters(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 14,
                "current_notes": [],
                "in_progress_notes": [],
                "blocked_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_browse_filters().as_dict() == {
        "projects": [],
        "groups": [],
        "tags": [],
        "harness": [],
        "model": [],
        "effort": [],
    }
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["browse_filters"]["tags"] == []




def test_version_thirteen_json_migrates_to_fourteen_with_hidden_flag(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 13,
                "current_notes": [],
                "in_progress_notes": [],
                "blocked_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [
                    {
                        "id": "p1",
                        "name": "alpha",
                        "color": [10, 20, 30],
                    }
                ],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    project = store.read_projects()[0]
    assert project.hidden is False
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert "hidden" not in document["projects"][0]




def test_version_twelve_json_migrates_to_thirteen_with_blocked_collection(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "send to agent",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": "medium",
        "project": None,
        "event_date": None,
        "notify_before": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
        "agent_harness": None,
        "agent_model": None,
        "agent_effort": None,
    }
    path.write_text(
        json.dumps(
            {
                "version": 12,
                "current_notes": [note],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_entries_sorted()[0].agent_harness is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["blocked_notes"] == []




def test_version_one_json_migrates_to_note_objects(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps({"version": 1, "current_notes": ["old"], "used_notes": ["used"]}),
        encoding="utf-8",
    )

    store = NotesStore(path=path, collection="current_notes")

    assert store.read_newest_first() == ["old"]
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["text"] == "old"
    assert document["used_notes"][0]["text"] == "used"
    assert document["done_notes"] == []
    assert document["projects"] == []




def test_version_two_json_migrates_by_adding_unset_priority(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "11111111-1111-1111-1111-111111111111",
        "text": "old style",
        "created_at": "2026-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
    }
    path.write_text(
        json.dumps({"version": 2, "current_notes": [note], "used_notes": []}),
        encoding="utf-8",
    )

    store = NotesStore(path=path, collection="current_notes")

    assert store.read_entries_sorted()[0].priority is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["priority"] is None
    assert document["current_notes"][0]["project"] is None
    assert document["current_notes"][0]["text"] == "old style"




def test_version_nine_json_migrates_to_ten_strips_event_deadlines(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 9,
                "current_notes": [
                    {
                        "id": "abc",
                        "text": "dated task",
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "deadline": "2030-02-01T17:00:00+00:00",
                        "notify": True,
                        "notified_at": None,
                        "priority": None,
                        "project": None,
                        "event_date": "2030-01-01T00:00+00:00",
                        "daily": False,
                        "daily_done_at": None,
                        "tags": [],
                    }
                ],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    entry = store.read_entries_sorted()[0]
    assert entry.deadline is None
    assert entry.notify_before is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["notify_before"] is None
    assert document["current_notes"][0]["deadline"] is None




def test_version_seven_json_migrates_to_eight_with_event_date(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 7,
                "current_notes": [
                    {
                        "id": "abc",
                        "text": "old event",
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "deadline": None,
                        "notify": True,
                        "notified_at": None,
                        "priority": None,
                        "project": None,
                        "tags": [],
                        "daily": False,
                        "daily_done_at": None,
                    }
                ],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is None
    assert entry.tags == []
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert "event_date" in document["current_notes"][0]
    assert "notify_before" in document["current_notes"][0]
    assert document["tags"] == []




def test_version_five_json_migrates_through_to_eight(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 5,
                "current_notes": [
                    {
                        "id": "abc",
                        "text": "legacy note",
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "deadline": None,
                        "notify": True,
                        "notified_at": None,
                        "priority": None,
                        "project": None,
                    }
                ],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    entry = store.read_entries_sorted()[0]
    assert entry.event_date is None
    assert entry.daily is False
    assert entry.tags == []
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert "event_date" in document["current_notes"][0]
    assert "notify_before" in document["current_notes"][0]
    assert "daily" in document["current_notes"][0]
    assert "tags" in document["current_notes"][0]




def test_version_eight_json_migrates_in_progress_collection(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "todo",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": "medium",
        "project": None,
        "event_date": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
    }
    path.write_text(
        json.dumps(
            {
                "version": 8,
                "current_notes": [note],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    store.ensure_exists()
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["in_progress_notes"] == []
    assert document["current_notes"][0]["priority"] == "medium"




def test_version_ten_json_migrates_with_empty_groups(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        json.dumps(
            {
                "version": 10,
                "current_notes": [],
                "in_progress_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    store.ensure_exists()
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["groups"] == []




def test_version_fifteen_json_migrates_to_sixteen_with_blocked_on(tmp_path):
    path = tmp_path / "notes.json"
    note = {
        "id": "n1",
        "text": "todo",
        "created_at": "2030-01-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": None,
        "project": None,
        "event_date": None,
        "notify_before": None,
        "daily": False,
        "daily_done_at": None,
        "tags": [],
        "agent_harness": None,
        "agent_model": None,
        "agent_effort": None,
    }
    path.write_text(
        json.dumps(
            {
                "version": 15,
                "current_notes": [note],
                "in_progress_notes": [],
                "blocked_notes": [],
                "used_notes": [],
                "done_notes": [],
                "projects": [],
                "tags": [],
                "groups": [],
                "browse_filters": BrowseFilterState.empty_dict(),
            }
        ),
        encoding="utf-8",
    )
    store = NotesStore(path=path, collection="current_notes")
    assert store.read_entries_sorted()[0].blocked_on is None
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["version"] == 23
    assert document["current_notes"][0]["blocked_on"] is None




def test_version_eighteen_json_migrates_to_nineteen_with_scheduled_collection(tmp_path):
    """A v18 document gains an empty ``scheduled_notes`` list and keeps its notes."""
    path = tmp_path / "notes.json"
    seed = NotesStore(path=path, collection="current_notes")
    seed.add("keep me", schedule_duration="01:00:00")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 18
    document.pop("scheduled_notes", None)
    path.write_text(json.dumps(document), encoding="utf-8")

    store = NotesStore(path=path, collection="current_notes")
    assert store.read_newest_first() == ["keep me"]
    migrated = json.loads(path.read_text(encoding="utf-8"))
    assert migrated["version"] == 23
    assert migrated["scheduled_notes"] == []
    assert migrated["current_notes"][0]["text"] == "keep me"
    assert migrated["current_notes"][0]["schedule_duration"] == "01:00:00"




def test_version_twentytwo_json_migrates_four_bands_into_three(tmp_path):
    """The old ``afternoon``/``evening`` bands fold into ``midday``/``night``."""
    path = tmp_path / "notes.json"
    seed = NotesStore(path=path, collection="current_notes")
    for text in ("lunch", "dinner", "dawn"):
        seed.add(text)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["version"] = 22
    for value, band in zip(
        document["current_notes"], ("afternoon", "evening", "morning")
    ):
        value["chronotype"] = band
    path.write_text(json.dumps(document), encoding="utf-8")

    store = NotesStore(path=path, collection="current_notes")
    bands = {entry.text: entry.chronotype for entry in store.read_entries_sorted()}
    assert bands == {"lunch": "midday", "dinner": "night", "dawn": "morning"}
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 23
