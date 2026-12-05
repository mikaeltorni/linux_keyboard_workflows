"""Machine-safe note operations for coding-agent tool calls.

The public helpers use the same locked JSON store, session working copy, and
Git-sync collaborator as the interactive notes app.  Every command mutates at
most one note and emits a stable-id JSON result; this module intentionally has
no delete operation.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from ..debug_logger import DebugLogger
from .backup import create_notes_backup
from .date_phrase import parse_local
from .in_progress_cli import _project_id_for_path, _resolve_notes_storage, resolve_project_dir
from .notes_store import NotesStore, ProjectEntry

_UNSET = object()
_EDITABLE_COLLECTIONS = (
    "current_notes",
    "in_progress_notes",
    "scheduled_notes",
    "blocked_notes",
)


def _tool_store(
    *,
    notes_file: str | Path | None,
    project_dir: str | Path | None,
    logger: DebugLogger,
    collection: str = "current_notes",
) -> tuple[Path, NotesStore]:
    """Resolve the current-notes store used by an agent command.

    Args:
        notes_file: Exact JSON document override, primarily for tests and
            explicit shared-store calls.
        project_dir: Phrase Automation checkout used for normal storage
            resolution when ``notes_file`` is omitted.
        logger: Shared repository logger.
        collection: Editable collection the returned store addresses.

    Returns:
        The exact document path and a ``current_notes`` store.
    """
    if notes_file is not None:
        path = Path(notes_file).expanduser()
        if path.suffix == ".txt":
            path = path.with_suffix(".json")
        return path, NotesStore(path, collection=collection, logger=logger)

    root = resolve_project_dir(Path(project_dir) if project_dir is not None else None)
    path, resolved = _resolve_notes_storage(root, logger=logger)
    return path, NotesStore(
        path,
        collection=collection,
        logger=logger,
        sync=resolved.sync,
        legacy_current_path=resolved.legacy_current_path,
        legacy_used_path=resolved.legacy_used_path,
    )


def _resolve_project(store: NotesStore, selector: str | None) -> ProjectEntry | None:
    """Resolve a project selector by stable id, name, or repository path.

    Args:
        store: Shared store containing the project catalog.
        selector: Project id, case-insensitive display name, or local checkout
            path. ``None`` leaves the task untagged.

    Returns:
        The matched project, or ``None`` when no selector was supplied.

    Raises:
        ValueError: If a non-empty selector does not identify exactly one
            configured notes project.
    """
    wanted = (selector or "").strip()
    if not wanted:
        return None
    projects = store.read_projects()
    direct = [
        project
        for project in projects
        if project.id == wanted or project.name.casefold() == wanted.casefold()
    ]
    if len(direct) == 1:
        return direct[0]

    path_id = _project_id_for_path(store, wanted)
    path_matches = [project for project in projects if project.id == path_id]
    if len(path_matches) == 1:
        return path_matches[0]
    raise ValueError(f"unknown notes project: {wanted}")


def _resolve_deadline(
    value: str | datetime | None,
    *,
    now: datetime | None,
) -> str | datetime | None:
    """Resolve an ISO value or natural-language task deadline.

    Args:
        value: ISO datetime, phrase such as ``tomorrow``/``monday``, explicit
            ``datetime``, or ``None`` to clear.
        now: Local reference time for relative phrases.

    Returns:
        A timezone-aware datetime/string accepted by :class:`NotesStore`, or
        ``None`` when clearing.

    Raises:
        ValueError: If the phrase cannot be parsed locally.
    """
    if value is None or isinstance(value, datetime):
        return value
    raw = value.strip()
    if not raw:
        raise ValueError("deadline must not be blank")
    reference = (now or datetime.now().astimezone()).astimezone()
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        parsed = None
    if parsed is not None:
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=reference.tzinfo)
    result = parse_local(raw, now=reference, kind="deadline")
    if not result.ok or result.start is None:
        raise ValueError(f"could not parse deadline phrase: {raw}")
    return result.start


def add_note_for_agent(
    text: str,
    *,
    notes_file: str | Path | None = None,
    project_dir: str | Path | None = None,
    project: str | None = None,
    deadline: str | datetime | None = None,
    priority: str | None = None,
    skills: list[str] | None = None,
    now: datetime | None = None,
    backup_dir: str | Path | None = None,
    logger: DebugLogger | None = None,
) -> dict[str, Any]:
    """Add exactly one todo note for an agent and return its stable linkage.

    Args:
        text: Full task text; multi-word input is preserved by argparse before
            the store performs its normal whitespace normalization.
        notes_file: Optional exact notes JSON path.
        project_dir: Optional Phrase Automation checkout for normal live-store
            resolution.
        project: Optional project id, display name, or repository path.
        deadline: Optional ISO datetime (or timezone-aware ``datetime``).
        priority: Optional ``high``, ``medium``, or ``low``.
        skills: Optional ordered dispatch-skill identifiers for agent launch.
        now: Local reference time used by relative/weekday deadline phrases.
        backup_dir: Optional private backup destination, useful for tests.
        logger: Shared centralized logger.

    Returns:
        JSON-serializable status, note metadata, exact document path, backup
        path, and closest-note similarity report.

    Raises:
        ValueError: If text is blank or the project selector is unknown.
    """
    active_logger = logger or DebugLogger(console_output=False)
    path, store = _tool_store(
        notes_file=notes_file,
        project_dir=project_dir,
        logger=active_logger,
    )
    normalized = store._normalize(text)
    if not normalized:
        raise ValueError("note text must not be blank")
    matched_project = _resolve_project(store, project)
    resolved_deadline = _resolve_deadline(deadline, now=now)
    note_id = str(uuid.uuid4())
    with store.mutation_transaction():
        backup = create_notes_backup(path, backup_dir=backup_dir) if path.exists() else None
        stored = store.add(
            normalized,
            note_id=note_id,
            project=matched_project.id if matched_project is not None else None,
            deadline=resolved_deadline,
            priority=priority,
            dispatch_skills=skills,
            detect_duplicates=True,
        )
    if not stored:  # Defensive: normalization above already rejects this path.
        raise ValueError("note text must not be blank")
    entry = next(item for item in store.read_entries_sorted() if item.id == note_id)
    similar = [
        {
            "score": round(match.score, 3),
            "collection": match.collection,
            "note_id": match.note.id,
            "text": match.note.text,
        }
        for match in store.last_similar_notes
    ]
    active_logger.file_log(
        "info",
        "tool_cli.py:add_note_for_agent",
        note_id=note_id,
        notes_file=str(path),
        project=entry.project,
        deadline=entry.deadline,
        similar_count=len(similar),
    )
    return {
        "status": "added",
        "notes_file": str(path),
        "backup_file": str(backup) if backup is not None else None,
        "note": {
            "id": entry.id,
            "text": entry.text,
            "project": entry.project,
            "deadline": entry.deadline,
            "priority": entry.priority,
            "dispatch_skills": entry.dispatch_skills,
        },
        "similar_notes": similar,
    }


def update_note_for_agent(
    note_id: str,
    *,
    notes_file: str | Path | None = None,
    project_dir: str | Path | None = None,
    text: str | object = _UNSET,
    project: str | None | object = _UNSET,
    deadline: str | datetime | None | object = _UNSET,
    notify: bool | object = _UNSET,
    priority: str | None | object = _UNSET,
    skills: list[str] | object = _UNSET,
    now: datetime | None = None,
    backup_dir: str | Path | None = None,
    logger: DebugLogger | None = None,
) -> dict[str, Any]:
    """Modify one note by stable id without moving or deleting it.

    Args:
        note_id: Stable id returned by ``note-add`` or the notes UI.
        notes_file: Optional exact notes JSON path.
        project_dir: Optional Phrase Automation checkout for live resolution.
        text: Replacement task text, or omitted to preserve it.
        project: Project selector, ``None`` to clear, or omitted to preserve.
        deadline: ISO/natural phrase, ``None`` to clear, or omitted to preserve.
        notify: Deadline-bell enabled state, or omitted to preserve it.
        priority: Priority, ``None`` to clear, or omitted to preserve.
        skills: Dispatch-skill list, empty to clear, or omitted to preserve.
        now: Local reference time for relative/weekday deadline phrases.
        backup_dir: Optional private backup destination, useful for tests.
        logger: Shared centralized logger.

    Returns:
        JSON-serializable updated note metadata and exact backup/store paths.

    Raises:
        ValueError: If no field was requested, metadata is invalid, or the id
            does not exist in an editable collection.
    """
    requested = (text, project, deadline, notify, priority, skills)
    if all(value is _UNSET for value in requested):
        raise ValueError("at least one field must be supplied")
    if text is not _UNSET and not " ".join(str(text).split()):
        raise ValueError("note text must not be blank")
    if notify is not _UNSET and not isinstance(notify, bool):
        raise ValueError("note notify state must be a boolean")
    if priority is not _UNSET and priority is not None and priority not in {
        "high",
        "medium",
        "low",
    }:
        raise ValueError(f"unknown note priority: {priority!r}")

    active_logger = logger or DebugLogger(console_output=False)
    path, catalog_store = _tool_store(
        notes_file=notes_file,
        project_dir=project_dir,
        logger=active_logger,
    )
    resolved_project: str | None | object = _UNSET
    if project is not _UNSET:
        matched = _resolve_project(catalog_store, project) if project is not None else None
        resolved_project = matched.id if matched is not None else None
    resolved_deadline: str | datetime | None | object = _UNSET
    if deadline is not _UNSET:
        resolved_deadline = _resolve_deadline(deadline, now=now)

    target_store: NotesStore | None = None
    for collection in _EDITABLE_COLLECTIONS:
        candidate = NotesStore(
            path,
            collection=collection,
            logger=active_logger,
            sync=catalog_store.sync,
            legacy_current_path=catalog_store.legacy_current_path,
            legacy_used_path=catalog_store.legacy_used_path,
        )
        if any(entry.id == note_id for entry in candidate.read_entries_sorted()):
            target_store = candidate
            break
    if target_store is None:
        raise ValueError(f"unknown editable note id: {note_id}")

    changes: dict[str, Any] = {}
    if text is not _UNSET:
        changes["text"] = text
    if resolved_project is not _UNSET:
        changes["project"] = resolved_project
    if resolved_deadline is not _UNSET:
        changes["deadline"] = resolved_deadline
    if notify is not _UNSET:
        changes["notify"] = notify
    if priority is not _UNSET:
        changes["priority"] = priority
    if skills is not _UNSET:
        changes["dispatch_skills"] = skills
    with target_store.mutation_transaction():
        backup = create_notes_backup(path, backup_dir=backup_dir)
        updated = target_store.update_tool_fields_by_id(note_id, **changes)
    if updated is None:  # A concurrent collection move can race the lookup.
        raise ValueError(f"note changed collection while updating: {note_id}")
    active_logger.file_log(
        "info",
        "tool_cli.py:update_note_for_agent",
        note_id=note_id,
        notes_file=str(path),
        collection=target_store.collection,
        project=updated.project,
        deadline=updated.deadline,
        notify=updated.notify,
    )
    return {
        "status": "updated",
        "notes_file": str(path),
        "backup_file": str(backup),
        "collection": target_store.collection,
        "note": {
            "id": updated.id,
            "text": updated.text,
            "project": updated.project,
            "deadline": updated.deadline,
            "notify": updated.notify,
            "priority": updated.priority,
            "dispatch_skills": updated.dispatch_skills,
        },
    }


__all__ = ["add_note_for_agent", "update_note_for_agent"]
