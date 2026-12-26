"""Complete a confirmed taskbar task through the focused-hotkey service."""

import hashlib
import os
from pathlib import Path
import socket

from ..agent_monitor.handoff_notes import handoff_notes_from_stores
from ..agent_monitor.launches import recovered_registry_entries_by_note_id
from ..agent_monitor.tracker_state import phrase_automation_link_from_registry, read_session_registry
from ..code_review.notes_completion import NotesCompletionService
from .git_sync import NotesGitConfig
from .in_progress_cli import _linked_in_progress_store, resolve_project_dir
from .notes_store import NotesStore
from .session_working_copy import resolve_session_working_copy_path
from .workspace_runtime import deactivate_session_by_id


def resolve_registered_task(entry, rows, note_id, notes_file, logger):
    """Resolve direct or recovered task ownership before any completion mutation.

    Parameters: entry - selected registered session; rows - full registry snapshot;
        note_id - optional explicitly confirmed note; notes_file - optional explicit document;
        logger - existing store diagnostic owner.
    Returns: the verified note id and existing notes path.
    """
    print(f"entry={object.__repr__(entry)} rows={object.__repr__(rows)} note_id={note_id} notes_file={notes_file} logger={logger}")
    linked_id, linked_file = phrase_automation_link_from_registry(entry)
    if linked_id and linked_file:
        target_id, target_file = linked_id, Path(linked_file).expanduser()
    elif linked_id or linked_file:
        raise ValueError("Selected ACC session has an incomplete note link")
    else:
        root = resolve_project_dir()
        session_file = resolve_session_working_copy_path(root)
        target_file = session_file if session_file.is_file() else NotesGitConfig.load().notes_path(root / "notes.json")
        if not target_file.is_file():
            raise ValueError("The active notes document is unavailable")
        source = _linked_in_progress_store(target_file, logger)
        candidates = handoff_notes_from_stores(source, source)
        _, recovered = recovered_registry_entries_by_note_id(rows, candidates)
        matches = [candidate_id for candidate_id, row in recovered.items() if row.get("id") == entry["id"]]
        if len(matches) != 1:
            raise ValueError("Selected ACC session has no unambiguous matching in-progress task")
        target_id = matches[0]
    if (note_id is not None and note_id != target_id) or (
        notes_file is not None and notes_file.expanduser().resolve() != target_file.resolve()
    ):
        raise ValueError("Selected ACC session no longer owns this note and notes document")
    result = target_id, target_file
    print(result)
    return result


def request_registered_task_review(session_id: str, *, logger=None) -> str:
    """Hand the selected taskbar session to the running F4 reviewer.

    Parameters: session_id - confirmed ACC registry ID; logger - diagnostic owner.
    Returns: the verified note ID after delivering the review request.
    """
    print(f"session_id={session_id} logger={logger}")
    rows = read_session_registry()
    matches = [row for row in rows if session_id and row.get("id") == session_id]
    if len(matches) != 1:
        raise ValueError("Selected ACC session no longer exists")
    entry = matches[0]
    tmux_name = str(entry.get("tmux_name") or "")
    if not tmux_name.startswith("acc-") or not tmux_name.isprintable():
        raise ValueError("The selected task has no registered terminal")
    note_id, _ = resolve_registered_task(entry, rows, None, None, logger)
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    address = "\0acc-terminal-review-" + hashlib.sha256(os.fsencode(runtime)).hexdigest()
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK) as sender:
        sender.sendto(f"close\n{tmux_name}".encode(), address)
    print(note_id)
    return note_id


def complete_registered_task(
    note_id: str | None,
    notes_file: Path | None,
    session_id: str,
    done_max_entries: int | None = 200,
    logger=None,
) -> tuple[bool, str]:
    """Resolve, backup and complete the selected task, then close its exact CLI.

    Parameters: note_id - explicit stable note id or None for session recovery;
        notes_file - explicit notes document or None for registered/runtime storage;
        session_id - confirmed ACC registry id; done_max_entries - Done retention cap;
        logger - existing store diagnostic owner.
    Returns: whether the task moved to Done and its resolved stable note id.
    """
    print(f"note_id={note_id} notes_file={notes_file} session_id={session_id} done_max_entries={done_max_entries} logger={logger}")
    rows = read_session_registry()
    entry = next((row for row in rows if row.get("id") == session_id), None)
    if not session_id or entry is None:
        raise ValueError("Selected ACC session no longer exists")
    target_id, target_file = resolve_registered_task(entry, rows, note_id, notes_file, logger)
    source = _linked_in_progress_store(target_file, logger)
    done = NotesStore(target_file, collection="done_notes", max_entries=done_max_entries)
    completion = NotesCompletionService(
        in_progress_store=source, done_store=done, logger=logger,
        deactivate_linked_session=lambda _note: deactivate_session_by_id(
            session_id, session_rows=rows, logger=logger),
    )
    moved = completion.complete(target_id)
    result = moved is not None, target_id
    print(result)
    return result
