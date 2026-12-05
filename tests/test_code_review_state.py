"""Persistence and notes-completion tests for worktree review."""

import json

from src.code_review.models import ReviewPosition
from src.code_review.notes_completion import NotesCompletionService
from src.code_review.state import ReviewStateStore
from src.notes.notes_store import NotesStore


def test_review_position_round_trips_and_state_file_is_private(tmp_path):
    path = tmp_path / "state" / "review.json"
    store = ReviewStateStore(path)
    position = ReviewPosition(
        session_token="token-1",
        worktree_path="/repo/worktree",
        file_path="src/app.py",
        line_index=8,
        reviewed_files=("README.md",),
        visited_pages=(("README.md", (0, 1)), ("src/app.py", (0,))),
    )

    store.save(position)

    assert store.load() == position
    assert path.stat().st_mode & 0o777 == 0o600


def test_review_position_loads_state_written_before_page_tracking(tmp_path):
    path = tmp_path / "state" / "review.json"
    path.parent.mkdir()
    path.write_text(
        json.dumps(
            {
                "session_token": "old-token",
                "worktree_path": "/repo/worktree",
                "file_path": "src/old.py",
                "line_index": 3,
                "reviewed_files": ["src/old.py"],
            }
        ),
        encoding="utf-8",
    )

    loaded = ReviewStateStore(path).load()

    assert loaded is not None
    assert loaded.reviewed_files == ("src/old.py",)
    assert loaded.visited_pages == ()


def test_complete_note_creates_backup_before_moving_to_done(tmp_path):
    notes_path = tmp_path / "notes.json"
    backup_dir = tmp_path / "backups"
    in_progress = NotesStore(notes_path, collection="in_progress_notes")
    done = NotesStore(notes_path, collection="done_notes")
    in_progress.add("Review this feature")
    note_id = in_progress.read_entries_sorted()[0].id
    before = notes_path.read_text(encoding="utf-8")

    moved = NotesCompletionService(
        in_progress_store=in_progress,
        done_store=done,
        backup_dir=backup_dir,
    ).complete(note_id)

    backups = list(backup_dir.glob("notes-*.json"))
    assert moved is not None and moved.id == note_id
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == before
    assert in_progress.read_entries_sorted() == []
    assert [entry.id for entry in done.read_entries_sorted()] == [note_id]


def test_complete_note_deactivates_its_linked_session(tmp_path):
    notes_path = tmp_path / "notes.json"
    in_progress = NotesStore(notes_path, collection="in_progress_notes")
    done = NotesStore(notes_path, collection="done_notes")
    in_progress.add("Review this feature")
    note_id = in_progress.read_entries_sorted()[0].id
    stopped: list[str] = []

    moved = NotesCompletionService(
        in_progress_store=in_progress,
        done_store=done,
        backup_dir=tmp_path / "backups",
        deactivate_linked_session=lambda completed_id: stopped.append(completed_id),
    ).complete(note_id)

    assert moved is not None
    assert stopped == [note_id]
