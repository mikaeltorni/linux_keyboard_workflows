"""The API task splitter proposes independent child tasks without writing notes."""

from unittest.mock import MagicMock
import json
import shutil

import pytest

from src.notes.notes_store import NotesStore
from src.notes.task_split import TaskSplitService
from src.openrouter_client import STATUS_OK, TextResult


def test_task_split_generates_distinct_tasks_from_selected_note(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.add("Build a settings page", project=None, priority="high")
    note = store.read_entries_sorted()[0]
    before = store.path.read_bytes()
    client = MagicMock()
    client.generate_text.return_value = TextResult(
        STATUS_OK,
        '{"tasks":["Add settings controls","Persist settings changes","Test settings behavior"]}',
    )

    result = TaskSplitService(client=client).generate(note)

    assert result.status == "ready"
    assert result.tasks == (
        "Add settings controls",
        "Persist settings changes",
        "Test settings behavior",
    )
    assert store.path.read_bytes() == before
    request = client.generate_text.call_args.kwargs
    assert "Build a settings page" in request["user_prompt"]
    assert request["event"] == "task_split"


def test_task_split_sends_revision_instructions_as_data(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.add("Build a settings page")
    note = store.read_entries_sorted()[0]
    client = MagicMock()
    client.generate_text.return_value = TextResult(
        STATUS_OK, '{"tasks":["Add controls","Add tests"]}'
    )

    result = TaskSplitService(client=client).generate(
        note, instructions="Split into more tasks and include accessibility"
    )

    assert result.status == "ready"
    payload = json.loads(client.generate_text.call_args.kwargs["user_prompt"])
    assert payload == {
        "task": "Build a settings page",
        "revision_instructions": "Split into more tasks and include accessibility",
    }


def test_task_split_uses_project_summary_during_backlog_review(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    project = store.add_project("Widget", (20, 30, 40))
    project = store.set_project_path(project.id, str(tmp_path))
    store.add("Improve settings", project=project.id)
    note = store.read_entries_sorted()[0]
    client = MagicMock()
    client.generate_text.return_value = TextResult(
        STATUS_OK, '{"tasks":["Add controls","Test settings"]}'
    )
    summary = MagicMock(status="ready")
    context_service = MagicMock()
    context_service.generate.return_value = summary
    context_service.context_from_result.return_value = "Widget uses GTK settings"

    result = TaskSplitService(client=client).generate(
        note,
        project=project,
        stores={"Todo": store},
        project_prompt_service=context_service,
    )

    assert result.status == "ready"
    context_service.generate.assert_called_once_with(project, {"Todo": store})
    payload = json.loads(client.generate_text.call_args.kwargs["user_prompt"])
    assert payload["project"]["name"] == "Widget"
    assert payload["project_context"] == "Widget uses GTK settings"
    assert payload["task"] == "Improve settings"


def test_task_split_rejects_invalid_or_duplicate_model_output(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.add("Build a settings page")
    note = store.read_entries_sorted()[0]
    client = MagicMock()
    service = TaskSplitService(client=client)

    for output in ('{"tasks":["one"]}', '{"tasks":["same","same"]}',
                   '{"tasks":["one","two"],"priority":"low"}', "not json"):
        client.generate_text.return_value = TextResult(STATUS_OK, output)
        assert service.generate(note).status == "invalid_response"


def test_accept_split_replaces_parent_atomically_and_preserves_properties(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path)
    project = store.add_project("Example", (20, 30, 40))
    assert store.add(
        "Build a settings page",
        priority="high",
        project=project.id,
        deadline="2026-10-01T18:00:00+03:00",
        notify=False,
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
        night_mode=True,
        schedule_duration="01:30:00",
    )
    store.add("Keep this other task")
    original = next(entry for entry in store.read_entries_sorted() if entry.text == "Build a settings page")
    document = json.loads(path.read_text())
    document["version"] = 999
    document["future_catalog"] = {"leave": "untouched"}
    parent_raw = next(value for value in document["current_notes"] if value["id"] == original.id)
    parent_raw["future_note_property"] = {"owner": "future checkout"}
    path.write_text(json.dumps(document))
    store = NotesStore(path)
    original = next(entry for entry in store.read_entries_sorted() if entry.id == original.id)
    backup = tmp_path / "before-split.json"

    children = store.replace_with_children_by_id(
        original,
        ("Add settings controls", "Persist settings changes", "Test settings behavior"),
        backup=lambda source: shutil.copy2(source, backup),
    )

    assert backup.exists()
    assert json.loads(backup.read_text()) == document
    result = json.loads(path.read_text())
    assert result["version"] == 999
    assert result["future_catalog"] == {"leave": "untouched"}
    assert {entry.text for entry in children} == {
        "Add settings controls", "Persist settings changes", "Test settings behavior"
    }
    assert len({entry.id for entry in children}) == 3
    assert original.id not in {value["id"] for value in result["current_notes"]}
    assert any(value["text"] == "Keep this other task" for value in result["current_notes"])
    for child in children:
        raw = next(value for value in result["current_notes"] if value["id"] == child.id)
        assert raw["future_note_property"] == {"owner": "future checkout"}
        for field in ("priority", "project", "deadline", "notify", "agent_harness",
                      "agent_model", "agent_effort", "night_mode", "schedule_duration"):
            assert raw[field] == parent_raw[field]
        assert raw["id"] != parent_raw["id"]
        assert raw["created_at"] != parent_raw["created_at"]


def test_accept_split_failure_keeps_original_document(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path)
    store.add("Build a settings page")
    original = store.read_entries_sorted()[0]
    before = path.read_bytes()

    with pytest.raises(OSError, match="backup unavailable"):
        store.replace_with_children_by_id(
            original, ("Add controls", "Persist changes"),
            backup=lambda _source: (_ for _ in ()).throw(OSError("backup unavailable")),
        )
    assert path.read_bytes() == before
    store.update_text_by_id(original.id, "Changed elsewhere")
    changed = path.read_bytes()
    assert store.replace_with_children_by_id(
        original, ("Add controls", "Persist changes"), backup=MagicMock()
    ) is None
    assert path.read_bytes() == changed


def test_f12_accept_applies_only_after_worker_and_reloads_list(tmp_path):
    from src.hotkey.notes_mode import NotesModeController
    from src.notes.task_split import TaskSplitResult
    from tests.test_notes_mode import _controller, _event
    from evdev import ecodes

    queued = []
    controller, overlay, store = _controller(tmp_path, notes=["Build settings"])
    assert isinstance(controller, NotesModeController)
    controller._task_split_thread_runner = queued.append
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Add controls", "Persist changes")
    )
    backup = tmp_path / "backup.json"
    controller._notes_backup = lambda source: shutil.copy2(source, backup)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop()()
    controller.drain_task_split_progress()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert {entry.text for entry in store.read_entries_sorted()} == {"Build settings"}
    queued.pop()()
    controller.drain_task_split_progress()

    assert controller.mode == "view"
    assert backup.exists()
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "Add controls", "Persist changes"
    }
    assert "Add controls" in overlay.last_update()
