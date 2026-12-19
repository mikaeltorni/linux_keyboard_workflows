"""Tests for test_code_review_controller: empty scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_empty_completion_review_can_confirm_done_without_commit(tmp_path):
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    workspace = repository.workspace
    repository.workspace = ReviewWorkspace(workspace.root, workspace.branch, (), workspace.worktrees, "empty")
    controller.open_for_note("note-1")
    assert "Enter" in overlay.last_text()
    for _ in range(5):
        controller.handle_key(ecodes.KEY_RIGHT)
    assert controller.pending_completion is None
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller.pending_completion is not None
    assert completed == []
    assert repository.commits == []
    for _ in range(5):
        controller.handle_key(ecodes.KEY_RIGHT)
    assert completed == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == ["note-1"]




def test_empty_completion_rechecks_changes_before_offering_done(tmp_path):
    controller, _overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    changed = repository.workspace
    repository.workspace = ReviewWorkspace(changed.root, changed.branch, (), changed.worktrees, "empty")
    controller.open_for_note("note-1")
    repository.workspace = changed
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller.pending_completion is None
    assert controller.workspace.files == changed.files
    assert completed == []
    assert repository.commits == []




def test_empty_review_finishes_only_selected_note_with_backup(tmp_path):
    """The real completion service moves only the requested temporary note."""
    from src.code_review.notes_completion import NotesCompletionService
    from src.notes.notes_store import NotesStore

    store = NotesStore(tmp_path / "notes.json", collection="in_progress_notes")
    done = NotesStore(tmp_path / "notes.json", collection="done_notes")
    store.add("Improve Code Generation")
    note_id = store.read_entries_sorted()[0].id
    store.add("Keep this task")
    stopped = []
    service = NotesCompletionService(
        in_progress_store=store, done_store=done, backup_dir=tmp_path / "backups",
        deactivate_linked_session=stopped.append,
    )
    controller, _overlay, _state, repository, _cursor, _completed = _controller(tmp_path)
    controller.complete_note = service.complete
    controller.session_provider = lambda: [ReviewSession(
        "claude", note_id, str(tmp_path), "Demo", "claude", 1, "Improve Code Generation",
    )]
    workspace = repository.workspace
    repository.workspace = ReviewWorkspace(workspace.root, workspace.branch, (), workspace.worktrees, "empty")
    controller.open_for_note(note_id)
    controller.handle_key(ecodes.KEY_ENTER)
    assert len(store.read_entries_sorted()) == 2
    controller.handle_key(ecodes.KEY_ENTER)
    assert [entry.text for entry in store.read_entries_sorted()] == ["Keep this task"]
    assert [entry.id for entry in done.read_entries_sorted()] == [note_id]
    assert stopped == [note_id]
    assert list((tmp_path / "backups").glob("notes-*.json"))
    assert repository.commits == []




def test_empty_review_acceptance_queues_io_and_load_errors_cannot_complete(tmp_path):
    queued = []
    controller, _overlay, _state, repository, _cursor, completed = _controller(tmp_path, submit=queued.append)
    workspace = repository.workspace
    repository.workspace = ReviewWorkspace(workspace.root, workspace.branch, (), workspace.worktrees, "empty")
    controller.open_for_note("note-1")
    while queued:
        queued.pop(0)()
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller.accepting
    assert queued
    assert controller.pending_completion is None
    assert completed == []
    while queued:
        queued.pop(0)()
    controller.close()
    controller.open_for_note("note-1")
    controller._apply_load_error(controller._generation, RuntimeError("Git unavailable"))
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller.pending_completion is None
    assert completed == []
