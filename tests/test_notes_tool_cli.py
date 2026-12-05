"""Tests for agent-callable notes creation and editing commands."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.notes.notes_store import NotesStore
from src.notes.tool_cli import add_note_for_agent, update_note_for_agent


def _seed_project(store: NotesStore, project_path: Path):
    project = store.add_project("ExampleProject", (20, 40, 60))
    assert project is not None
    updated = store.set_project_path(project.id, str(project_path))
    assert updated is not None
    return updated


def test_add_note_for_agent_writes_one_project_tagged_task_and_backup(tmp_path):
    """The add tool returns stable linkage and backs up the exact source first."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(notes_file)
    store.ensure_exists()
    project_path = tmp_path / "example"
    project_path.mkdir()
    project = _seed_project(store, project_path)

    result = add_note_for_agent(
        "Improve the project discovery docs",
        notes_file=notes_file,
        project=str(project_path),
        deadline=datetime.fromisoformat("2026-08-29T18:00:00+03:00"),
        backup_dir=tmp_path / "backups",
    )

    assert result["status"] == "added"
    assert result["notes_file"] == str(notes_file)
    assert result["backup_file"]
    assert Path(result["backup_file"]).read_bytes()
    entry = NotesStore(notes_file).read_entries_sorted()[0]
    assert entry.id == result["note"]["id"]
    assert entry.text == "Improve the project discovery docs"
    assert entry.project == project.id
    assert entry.deadline == "2026-08-29T18:00+03:00"


def test_add_note_for_agent_preserves_unknown_shared_fields(tmp_path):
    """An older tool checkout must retain fields owned by newer checkouts."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(notes_file)
    store.add("existing")
    document = json.loads(notes_file.read_text(encoding="utf-8"))
    document["future_top_level"] = {"keep": True}
    document["current_notes"][0]["future_note_field"] = "keep"
    notes_file.write_text(json.dumps(document), encoding="utf-8")

    add_note_for_agent(
        "new task",
        notes_file=notes_file,
        backup_dir=tmp_path / "backups",
    )

    persisted = json.loads(notes_file.read_text(encoding="utf-8"))
    assert persisted["future_top_level"] == {"keep": True}
    existing = next(note for note in persisted["current_notes"] if note["text"] == "existing")
    assert existing["future_note_field"] == "keep"


def test_add_note_for_agent_rejects_unknown_project_without_mutation(tmp_path):
    """A typo must not silently create an untagged task."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(notes_file)
    store.add("keep")
    before = notes_file.read_bytes()

    with pytest.raises(ValueError, match="unknown notes project"):
        add_note_for_agent(
            "must stay absent",
            notes_file=notes_file,
            project="missing-project",
            backup_dir=tmp_path / "backups",
        )

    assert notes_file.read_bytes() == before


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("today", "2026-08-29T09:00+03:00"),
        ("tomorrow", "2026-08-30T09:00+03:00"),
        ("sunday", "2026-08-30T09:00+03:00"),
        ("monday", "2026-08-31T09:00+03:00"),
    ],
)
def test_add_note_for_agent_resolves_relative_and_weekday_deadlines(
    tmp_path, phrase, expected
):
    """Relative scheduling uses the caller's local calendar, not string guesses."""
    notes_file = tmp_path / "notes.json"

    result = add_note_for_agent(
        f"task for {phrase}",
        notes_file=notes_file,
        deadline=phrase,
        now=datetime.fromisoformat("2026-08-29T12:00:00+03:00"),
        backup_dir=tmp_path / "backups",
    )

    assert result["note"]["deadline"] == expected


def test_add_note_for_agent_stores_dispatch_skills_in_the_initial_write(tmp_path):
    """A task's selected skill is present immediately, without a second mutation."""
    notes_file = tmp_path / "notes.json"

    result = add_note_for_agent(
        "Optimize repository SEO",
        notes_file=notes_file,
        skills=["github-seo", "github-seo"],
        backup_dir=tmp_path / "backups",
    )

    entry = NotesStore(notes_file).read_entries_sorted()[0]
    assert result["note"]["dispatch_skills"] == ["github-seo"]
    assert entry.dispatch_skills == ["github-seo"]


def test_add_note_for_agent_records_exactly_one_git_sync_change(tmp_path, monkeypatch):
    """One task tool call maps to one notes-sync commit request."""
    notes_file = tmp_path / "notes.json"
    sync = MagicMock()
    resolved = NotesStore(
        notes_file,
        collection="in_progress_notes",
        sync=sync,
    )
    resolved.ensure_exists()
    monkeypatch.setattr(
        "src.notes.tool_cli._resolve_notes_storage",
        lambda _root, logger: (notes_file, resolved),
    )

    add_note_for_agent(
        "one task, one commit",
        project_dir=tmp_path,
        skills=["github-seo"],
        backup_dir=tmp_path / "backups",
    )

    sync.record_change.assert_called_once_with("Add note")


def test_update_note_for_agent_changes_selected_fields_and_preserves_unknowns(tmp_path):
    """Stable-id updates are additive and leave unowned shared data untouched."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(notes_file)
    first_project = _seed_project(store, tmp_path)
    second_path = tmp_path / "second"
    second_path.mkdir()
    second = store.add_project("SecondProject", (80, 90, 100))
    assert second is not None
    second = store.set_project_path(second.id, str(second_path))
    assert second is not None
    store.add("old wording", project=first_project.id)
    note_id = store.read_entries_sorted()[0].id
    document = json.loads(notes_file.read_text(encoding="utf-8"))
    document["future_top_level"] = ["keep"]
    document["current_notes"][0]["future_note_field"] = {"keep": True}
    notes_file.write_text(json.dumps(document), encoding="utf-8")

    result = update_note_for_agent(
        note_id,
        notes_file=notes_file,
        text="new wording",
        project=str(second_path),
        deadline="next monday 17:30",
        priority="high",
        skills=["github-seo"],
        now=datetime.fromisoformat("2026-08-29T12:00:00+03:00"),
        backup_dir=tmp_path / "backups",
    )

    assert result["status"] == "updated"
    entry = NotesStore(notes_file).read_entries_sorted()[0]
    assert entry.text == "new wording"
    assert entry.project == second.id
    assert entry.deadline == "2026-08-31T17:30+03:00"
    assert entry.priority == "high"
    assert entry.dispatch_skills == ["github-seo"]
    persisted = json.loads(notes_file.read_text(encoding="utf-8"))
    assert persisted["future_top_level"] == ["keep"]
    assert persisted["current_notes"][0]["future_note_field"] == {"keep": True}


def test_update_note_for_agent_requires_a_change_and_never_removes_note(tmp_path):
    """An empty update is rejected and the target task remains byte-exact."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(notes_file)
    store.add("keep me")
    note_id = store.read_entries_sorted()[0].id
    before = notes_file.read_bytes()

    with pytest.raises(ValueError, match="at least one field"):
        update_note_for_agent(
            note_id,
            notes_file=notes_file,
            backup_dir=tmp_path / "backups",
        )

    assert notes_file.read_bytes() == before
    assert NotesStore(notes_file).read_newest_first() == ["keep me"]


def test_update_note_for_agent_enables_notify_and_preserves_omitted_fields(tmp_path):
    """Enabling the bell is an additive field update that never moves the note."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(notes_file)
    store.add(
        "ship the seo pass",
        deadline="2026-09-02T23:59:00+03:00",
        notify=False,
        priority="medium",
    )
    original = store.read_entries_sorted()[0]
    document = json.loads(notes_file.read_text(encoding="utf-8"))
    document["future_top_level"] = {"keep": True}
    document["current_notes"][0]["future_note_field"] = "keep"
    notes_file.write_text(json.dumps(document), encoding="utf-8")

    result = update_note_for_agent(
        original.id,
        notes_file=notes_file,
        notify=True,
        backup_dir=tmp_path / "backups",
    )

    assert result["status"] == "updated"
    assert result["note"]["id"] == original.id
    assert result["note"]["notify"] is True
    assert result["note"]["text"] == "ship the seo pass"
    assert result["note"]["deadline"] == original.deadline
    assert result["note"]["priority"] == "medium"
    persisted = json.loads(notes_file.read_text(encoding="utf-8"))
    current = persisted["current_notes"]
    assert len(current) == 1
    assert current[0]["id"] == original.id
    assert current[0]["notify"] is True
    assert current[0]["text"] == "ship the seo pass"
    assert current[0]["deadline"] == original.deadline
    assert current[0]["priority"] == "medium"
    assert persisted["future_top_level"] == {"keep": True}
    assert current[0]["future_note_field"] == "keep"
    assert NotesStore(notes_file).read_newest_first() == ["ship the seo pass"]


def test_update_note_for_agent_enables_notify_alongside_deadline(tmp_path):
    """Deadline and bell can change in the same one-note update."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(notes_file)
    store.add("one-repo-per-day", deadline="2026-09-02T23:59:00+03:00", notify=False)
    note_id = store.read_entries_sorted()[0].id

    result = update_note_for_agent(
        note_id,
        notes_file=notes_file,
        deadline="2026-09-09T23:59:00+03:00",
        notify=True,
        backup_dir=tmp_path / "backups",
    )

    entry = NotesStore(notes_file).read_entries_sorted()[0]
    assert result["status"] == "updated"
    assert result["note"]["id"] == note_id
    assert result["note"]["notify"] is True
    assert result["note"]["deadline"] == "2026-09-09T23:59+03:00"
    assert entry.id == note_id
    assert entry.text == "one-repo-per-day"
    assert entry.notify is True
    assert entry.deadline == "2026-09-09T23:59+03:00"


@pytest.mark.parametrize("managed", [True, False])
def test_note_add_inherited_session_override_retains_managed_git_sync(tmp_path, monkeypatch, managed):
    """Keep Git commits for the live session while leaving foreign files isolated.

    Parameters: tmp_path - isolated Notes checkout; monkeypatch - storage collaborators; managed - whether the inherited path is the managed session.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, managed={managed}")
    session = tmp_path / ".notes-session" / "notes.json"
    inherited = session if managed else tmp_path / "foreign.json"
    store = NotesStore(inherited)
    store.add("keep existing")
    persisted = tmp_path / "persisted" / "notes.json"
    config = MagicMock()
    config.mode = "git"
    config.notes_path.return_value = persisted
    sync = MagicMock()
    factory = MagicMock(return_value=sync)
    monkeypatch.setattr("src.notes.in_progress_cli.NotesGitConfig.load", lambda: config)
    monkeypatch.setattr("src.notes.in_progress_cli.NotesGitSync", factory)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(inherited))
    monkeypatch.delenv("PHRASE_AUTOMATION_NOTES_SESSION_FILE", raising=False)
    result = add_note_for_agent("Recreate AFK task", project_dir=tmp_path, backup_dir=tmp_path / "backups")
    assert result["status"] == "added"
    assert result["notes_file"] == str(inherited)
    assert sync.record_change.call_count == (1 if managed else 0)
    if managed:
        factory.call_args.kwargs["pre_commit_flush"]()
        saved = json.loads(persisted.read_text())
        assert [note["text"] for note in saved["current_notes"]] == ["keep existing", "Recreate AFK task"]
    else:
        factory.assert_not_called()
        assert not persisted.exists()
    print(None)
