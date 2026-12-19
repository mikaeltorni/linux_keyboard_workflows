"""Tests for test_code_review_controller: section scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_section_backspace_confirms_before_archiving_the_focused_note(tmp_path):
    """§+Backspace asks first, then archives the focused window's note."""
    from src.code_review.controller import VIBE_ARCHIVE_OVERLAY_COLOR

    controller, overlay, archived = _archive_controller(tmp_path)
    controller.focused_window_center_provider = lambda: (400, 300)

    decision = controller.open_for_title_action("first - Demo - feature/review", "archive")

    assert decision == (False, None, None)
    assert archived == []  # nothing moves before the confirmation
    assert controller.pending_vibe_complete == ("note-1",)
    assert controller._vibe_confirm_ui is True
    assert controller.workspace is None
    text = overlay.last_text()
    assert "archive" in text.lower()
    assert "Enter = confirm" in text
    assert "P = push" not in text  # pushing belongs to completion only
    assert overlay.last_color() == VIBE_ARCHIVE_OVERLAY_COLOR
    assert ("center_at", 400, 300) in overlay.calls

    controller.handle_key(ecodes.KEY_ENTER)

    assert archived == ["note-1"]
    assert "Archived" in overlay.last_text()




def test_section_backspace_archive_cancel_leaves_the_note_in_progress(tmp_path):
    """Esc on the amber archive confirm aborts without touching the store."""
    controller, _overlay, archived = _archive_controller(tmp_path)

    controller.open_for_title_action("first - Demo - feature/review", "archive")
    controller.handle_key(ecodes.KEY_ESC)

    assert archived == []
    assert controller.active is False
    assert controller.pending_vibe_complete is None
    assert controller._vibe_confirm_ui is False




def test_section_backspace_archives_via_notes_completion_service(tmp_path):
    """§+Backspace drives a real backup + used_notes move + session teardown."""
    from src.code_review.notes_completion import NotesCompletionService
    from src.notes.notes_store import NotesStore

    notes_path = tmp_path / "notes.json"
    backup_dir = tmp_path / "backups"
    in_progress = NotesStore(notes_path, collection="in_progress_notes")
    done = NotesStore(notes_path, collection="done_notes", max_entries=200)
    history = NotesStore(notes_path, collection="used_notes", max_entries=500)
    in_progress.add("Abandon this task")
    note_id = in_progress.read_entries_sorted()[0].id
    stopped: list[str] = []
    service = NotesCompletionService(
        in_progress_store=in_progress,
        done_store=done,
        history_store=history,
        backup_dir=backup_dir,
        deactivate_linked_session=stopped.append,
    )
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: [],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=service.complete,
        archive_note=service.archive,
        resolve_note_ids_for_title=lambda title: [note_id],
        submit=lambda work: work(),
    )

    controller.open_for_title_action("Abandon this task - Demo - main", "archive")
    assert in_progress.read_entries_sorted()  # untouched until confirmed
    controller.handle_key(ecodes.KEY_ENTER)

    assert in_progress.read_entries_sorted() == []
    assert [entry.id for entry in history.read_entries_sorted()] == [note_id]
    assert done.read_entries_sorted() == []
    # The archived task's agent session and Kitty window are torn down too.
    assert stopped == [note_id]
    assert list(backup_dir.glob("notes-*.json"))




def test_section_delete_warns_before_deleting_the_focused_note(tmp_path):
    """§+Delete shows a red warning card; only Enter destroys the note."""
    from src.code_review.controller import VIBE_DELETE_OVERLAY_COLOR

    overlay = _Overlay()
    deleted: list[str] = []
    controller = CodeReviewController(
        overlay=overlay,
        session_provider=lambda: [
            ReviewSession("one", "note-1", str(tmp_path), "Demo", "codex", 1, "first"),
        ],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=lambda note_id: True,
        delete_note=lambda note_id: deleted.append(note_id) or True,
        resolve_note_ids_for_title=lambda title: ["note-1"],
        submit=lambda work: work(),
    )

    decision = controller.open_for_title_action("first - Demo - feature/review", "delete")

    assert decision == (False, None, None)
    assert deleted == []
    text = overlay.last_text()
    assert "⚠" in text
    assert "permanently" in text
    assert "backup" in text  # the warning names the only recovery path
    assert "P = push" not in text
    assert overlay.last_color() == VIBE_DELETE_OVERLAY_COLOR

    controller.handle_key(ecodes.KEY_ENTER)

    assert deleted == ["note-1"]
    assert "Deleted" in overlay.last_text()




def test_section_delete_deletes_via_notes_completion_service(tmp_path):
    """§+Delete backs up, removes without archiving, and closes the session."""
    from src.code_review.notes_completion import NotesCompletionService
    from src.notes.notes_store import NotesStore

    notes_path = tmp_path / "notes.json"
    backup_dir = tmp_path / "backups"
    in_progress = NotesStore(notes_path, collection="in_progress_notes")
    done = NotesStore(notes_path, collection="done_notes", max_entries=200)
    history = NotesStore(notes_path, collection="used_notes", max_entries=500)
    in_progress.add("Scrap this task")
    note_id = in_progress.read_entries_sorted()[0].id
    stopped: list[str] = []
    service = NotesCompletionService(
        in_progress_store=in_progress,
        done_store=done,
        history_store=history,
        backup_dir=backup_dir,
        deactivate_linked_session=stopped.append,
    )
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: [],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=service.complete,
        archive_note=service.archive,
        delete_note=service.delete,
        resolve_note_ids_for_title=lambda title: [note_id],
        submit=lambda work: work(),
    )

    controller.open_for_title_action("Scrap this task - Demo - main", "delete")
    assert in_progress.read_entries_sorted()  # untouched until the warning is accepted
    controller.handle_key(ecodes.KEY_ENTER)

    assert in_progress.read_entries_sorted() == []
    # Gone for good: not filed under done or the archive either.
    assert history.read_entries_sorted() == []
    assert done.read_entries_sorted() == []
    assert stopped == [note_id]
    assert list(backup_dir.glob("notes-*.json"))




def test_section_delete_cancel_keeps_the_note(tmp_path):
    """Esc on the delete warning must leave the note in progress."""
    from src.code_review.notes_completion import NotesCompletionService
    from src.notes.notes_store import NotesStore

    notes_path = tmp_path / "notes.json"
    in_progress = NotesStore(notes_path, collection="in_progress_notes")
    done = NotesStore(notes_path, collection="done_notes", max_entries=200)
    in_progress.add("Keep this task")
    note_id = in_progress.read_entries_sorted()[0].id
    service = NotesCompletionService(
        in_progress_store=in_progress,
        done_store=done,
        backup_dir=tmp_path / "backups",
    )
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: [],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=service.complete,
        delete_note=service.delete,
        resolve_note_ids_for_title=lambda title: [note_id],
        submit=lambda work: work(),
    )

    controller.open_for_title_action("Keep this task - Demo - main", "delete")
    controller.handle_key(ecodes.KEY_ESC)

    assert [entry.id for entry in in_progress.read_entries_sorted()] == [note_id]
    assert controller.active is False




def test_section_home_confirms_before_returning_the_task_to_todo(tmp_path):
    """§+Home on an agent window asks first, then demotes the note to todo."""
    from src.code_review.controller import VIBE_TODO_OVERLAY_COLOR

    overlay = _Overlay()
    demoted: list[str] = []
    controller = CodeReviewController(
        overlay=overlay,
        session_provider=lambda: [
            ReviewSession("one", "note-1", str(tmp_path), "Demo", "codex", 1, "first"),
        ],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=lambda note_id: True,
        todo_note=lambda note_id: demoted.append(note_id) or True,
        resolve_note_ids_for_title=lambda title: ["note-1"],
        submit=lambda work: work(),
    )

    controller.open_for_title_action("first - Demo - feature/review", "todo")

    assert demoted == []
    text = overlay.last_text()
    assert "todo list" in text
    assert "Enter = confirm" in text
    assert overlay.last_color() == VIBE_TODO_OVERLAY_COLOR

    controller.handle_key(ecodes.KEY_ENTER)

    assert demoted == ["note-1"]
    assert "todo list" in overlay.last_text()




def test_section_home_moves_back_to_todo_via_notes_completion_service(tmp_path):
    """§+Home backs up, returns the note to current_notes, and closes the session."""
    from src.code_review.notes_completion import NotesCompletionService
    from src.notes.notes_store import NotesStore

    notes_path = tmp_path / "notes.json"
    backup_dir = tmp_path / "backups"
    todo = NotesStore(notes_path, collection="current_notes")
    in_progress = NotesStore(notes_path, collection="in_progress_notes")
    done = NotesStore(notes_path, collection="done_notes", max_entries=200)
    history = NotesStore(notes_path, collection="used_notes", max_entries=500)
    in_progress.add("Not ready after all")
    note_id = in_progress.read_entries_sorted()[0].id
    stopped: list[str] = []
    service = NotesCompletionService(
        in_progress_store=in_progress,
        done_store=done,
        history_store=history,
        todo_store=todo,
        backup_dir=backup_dir,
        deactivate_linked_session=stopped.append,
    )
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: [],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=service.complete,
        todo_note=service.move_to_todo,
        resolve_note_ids_for_title=lambda title: [note_id],
        submit=lambda work: work(),
    )

    controller.open_for_title_action("Not ready after all - Demo - main", "todo")
    assert in_progress.read_entries_sorted()  # untouched until confirmed
    controller.handle_key(ecodes.KEY_ENTER)

    assert in_progress.read_entries_sorted() == []
    assert [entry.id for entry in todo.read_entries_sorted()] == [note_id]
    assert history.read_entries_sorted() == []
    assert done.read_entries_sorted() == []
    assert stopped == [note_id]
    assert list(backup_dir.glob("notes-*.json"))




def test_section_home_cancel_keeps_the_task_in_progress(tmp_path):
    """Esc on the blue todo confirm leaves the task where it was."""
    demoted: list[str] = []
    controller = CodeReviewController(
        overlay=_Overlay(),
        session_provider=lambda: [],
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=lambda note_id: True,
        todo_note=lambda note_id: demoted.append(note_id) or True,
        resolve_note_ids_for_title=lambda title: ["note-1"],
        submit=lambda work: work(),
    )

    controller.open_for_title_action("first - Demo - x", "todo")
    controller.handle_key(ecodes.KEY_ESC)

    assert demoted == []
    assert controller.active is False
