"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): sort.

The facade notes_store.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields as dataclass_fields, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from collections.abc import Iterable, Mapping
from typing import Any, Callable, Iterator
from ..base_component import BaseComponent
from .backup import create_notes_backup
from .agent_title import is_agent_title
from .browse_filter import BrowseFilterState, FILTER_CATEGORIES, FILTER_NONE
from .acc_projects import ProjectDocument, attach_projects, persist_projects
from .document_lock import document_lock
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_store")

from .notes_store_AgentPreset import AgentPreset
from .notes_store_GroupEntry import GroupEntry
from .notes_store_NoteEntry import NoteEntry
from .notes_store_constants import _UNSET


def _impl_NotesStore_update_agent_preset(self, preset_id: str, harness: str, model: str | None, effort: str | None):
    """Replace a reusable preset, returning ``None`` when it no longer exists."""
    _facade()._validate_agent_preset(harness, model, effort)
    preset = _facade().AgentPreset(preset_id, harness, model, effort)
    with self._lock:
        document = self._read_document()
        if not any(value["id"] == preset_id for value in document["agent_presets"]):
            return None
        document["agent_presets"] = [
            {**value, **preset.as_dict()} if value["id"] == preset_id else value
            for value in document["agent_presets"]
        ]
        self._write_document(document)
    self.logger.info("notes_store.py:update_agent_preset", preset_id=preset_id)
    self._record_change("Edit agent preset")
    return preset


def _impl_NotesStore__tag_slot_map(self, document: dict[str, Any]):
    """Map each tag id to its 1-based quick-assign slot (list position)."""
    return {value["id"]: i + 1 for i, value in enumerate(document["tags"])}


def _impl_NotesStore__sort_active_entries(self, entries: list[NoteEntry]):
    """Sort active notes with the project/tag-aware active sort key.

    Reads the project and tag ordering from the shared document so notes
    tie-break by their assigned quick-assign slot; see :func:`_active_sort_key`.
    """
    document = self._read_document()
    project_slots = self._project_slot_map(document)
    tag_slots = self._tag_slot_map(document)
    return sorted(
        entries,
        key=lambda entry: _facade()._active_sort_key(entry, project_slots, tag_slots),
    )


def _impl_NotesStore_subscribe_notification_dismissed(self, listener: Callable[[str], None]):
    """Register a callback invoked when a note's visible alert should close.

    Args:
        listener: Callable receiving the stable note id after an alert is
            disabled, acknowledged by paste, or removed.
    """
    if listener not in self._notification_dismissed_listeners:
        self._notification_dismissed_listeners.append(listener)


def _impl_NotesStore_update_text_and_metadata_at(self, sorted_index: int, note: str, *, deadline: str | datetime | None, event_date: str | datetime | None=None, notify_before: str | timedelta | None=None, notify: bool, priority: str | None, project: str | None=None, daily: bool=False, tags: list[str] | None=None, agent_harness: str | None=None, agent_model: str | None=None, agent_effort: str | None=None, night_mode: bool | object=_UNSET, cannot_one_agent: bool | object=_UNSET, schedule_duration: str | timedelta | None | object=_UNSET, images: list[str] | None=None, multiline: bool=False):
    """Atomically replace a selected note's text and compose metadata.

    ``night_mode`` and ``cannot_one_agent`` default to :data:`_UNSET` so
    callers that only change unrelated metadata (e.g. the per-note
    agent-config editor saving harness/model/effort) preserve those flags
    instead of clearing them. Pass an explicit ``True``/``False`` to change
    either flag.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        note: Replacement note text.
        deadline: Optional timezone-aware deadline.
        event_date: Optional timezone-aware event date and time.
        notify_before: Optional ``HH:MM:SS`` duration before an event date.
        notify: Whether deadline notification is enabled.
        priority: Optional high, medium, or low priority.
        project: Optional stable id of the tagged project.
        daily: Whether the note is a recurring daily task. Clearing the flag
            also clears any recorded ``daily_done_at``; keeping it set
            preserves today's done state so editing text never un-crosses a
            task already marked done.
        tags: Optional list of stable tag ids attached to the note; replacing
            it overwrites the existing tag set wholesale.
        images: Replacement private copied-image filenames. ``None`` keeps
            the card's existing attachments.
        multiline: When ``True``, preserve embedded newlines (inline
            multi-line editing) instead of collapsing to a single line.

    Returns:
        The updated stable note, or None for an invalid index or blank text.
    """
    normalized = self._normalize(note, multiline=multiline)
    normalized_deadline = _facade()._normalize_deadline(deadline)
    normalized_event_date = _facade()._normalize_event_date(event_date)
    normalized_notify_before = _facade()._normalize_notify_before(notify_before)
    if normalized_event_date is not None:
        normalized_deadline = None
    _facade()._validate_metadata(notify=notify, priority=priority, project=project, tags=tags, agent_harness=agent_harness, agent_model=agent_model, agent_effort=agent_effort)
    if images is not None and not all(_facade()._valid_image_name(image) for image in images):
        raise ValueError("invalid note image attachment")
    if not normalized:
        return None
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        normalized_schedule = (
            target.schedule_duration
            if schedule_duration is _facade()._UNSET
            else _facade()._normalize_notify_before(schedule_duration)
        )
        notified_at = target.notified_at
        if (
            normalized_deadline != target.deadline
            or normalized_notify_before != target.notify_before
            or (not target.notify and notify)
        ):
            notified_at = None
        daily_done_at = target.daily_done_at if daily else None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "text": normalized,
                "edited_at": _facade()._edit_stamp(target, normalized),
                "deadline": normalized_deadline,
                "event_date": normalized_event_date,
                "notify_before": normalized_notify_before,
                "notify": notify,
                "notified_at": notified_at,
                "priority": priority,
                "project": project,
                "daily": daily,
                "daily_done_at": daily_done_at,
                "tags": tags if tags is not None else list(target.tags),
                "agent_harness": agent_harness,
                "agent_model": agent_model,
                "agent_effort": agent_effort,
                "night_mode": target.night_mode if night_mode is _facade()._UNSET else night_mode,
                "cannot_one_agent": (
                    target.cannot_one_agent
                    if cannot_one_agent is _facade()._UNSET
                    else cannot_one_agent
                ),
                "schedule_duration": normalized_schedule,
                "images": list(target.images) if images is None else list(images),
                # Editing/replacing a schedule restarts it only for an
                # unlocked active note; a chained child stays frozen.
                "schedule_started_at": (
                    target.schedule_started_at
                    if schedule_duration is _facade()._UNSET
                    else (
                        _facade().datetime.now(_facade().timezone.utc).isoformat(timespec="microseconds")
                        if normalized_schedule is not None and target.blocked_on is None
                        else None
                    )
                ),
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_text_and_metadata_at",
        note_id=updated.id,
        deadline=updated.deadline,
        notify=updated.notify,
        priority=updated.priority,
    )
    self._record_change("Edit note and metadata")
    if target.notify and not updated.notify:
        self._emit_notification_dismissed(updated.id)
    return updated


def _impl_NotesStore_terminal_launch_ids(self):
    """Read only active CLI launches that have never changed collection.
    Parameters: self - source notes store.
    Returns: IDs eligible for abandoned-launch recovery.
    """
    print(f"self={object.__repr__(self)}", file=_facade().sys.stderr)
    result = set()
    if self.collection == "in_progress_notes":
        with self._lock:
            result = {
                row["id"] for row in self._read_document()[self.collection]
                if row.get("terminal_launch") is True and not row.get("benched")
                and not row.get("agent_transferred") and not row.get("watched_acc_session_id")
            }
    print(result, file=_facade().sys.stderr)
    return result


def _impl_NotesStore_touch_at(self, sorted_index: int):
    """Bump a displayed entry to the newest history position, data intact.

    Only ``created_at`` is refreshed so newest-first views show the entry
    on top; deadline, priority, project, and notification state are
    preserved verbatim.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.

    Returns:
        The bumped entry, or ``None`` when the index is out of range.
    """
    self.log_entry(
        "notes_store.py_touch_at", collection=self.collection, index=sorted_index
    )
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        bumped = {
            **next(
                dict(value)
                for value in document[self.collection]
                if value["id"] == target.id
            ),
            **_facade().asdict(target),
            "created_at": _facade().datetime.now(_facade().timezone.utc).isoformat(timespec="microseconds"),
        }
        document[self.collection] = [
            value for value in document[self.collection] if value["id"] != target.id
        ]
        document[self.collection].append(bumped)
        self._write_document(document)
    self._record_change("Bump note to newest")
    return _facade()._note_entry_from_value(bumped)


def _impl_NotesStore_toggle_notification_at(self, sorted_index: int):
    """Toggle deadline alerts for the selected note and persist immediately.

    Parameters: self - notes store; sorted_index - position in sorted collection.
    Returns: selected note after the edit, or None for a missing position.
    """
    print(f"self={object.__repr__(self)} sorted_index={sorted_index}")
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            print(None)
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "notify": not target.notify,
                "notified_at": None if not target.notify else target.notified_at,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:toggle_notification_at",
        note_id=updated.id,
        enabled=updated.notify,
    )
    self._record_change("Toggle note notification")
    if not updated.notify:
        self._emit_notification_dismissed(updated.id)
    print("result=<private note>")
    return updated


def _impl_NotesStore_toggle_night_mode_at(self, sorted_index: int):
    """Toggle the autonomous night-mode flag on the selected note.

    Night mode tells a coding agent to finish the task independently without
    asking the user any architecture or approach questions. The flag is pure
    additive metadata: it never bumps the document schema version and is
    preserved unchanged by other worktrees (see AGENTS.md "Shared Notes Store
    Compatibility").

    Parameters: self - notes store; sorted_index - position in sorted collection.
    Returns: selected note after the edit, or None for a missing position.
    """
    print(f"self={object.__repr__(self)} sorted_index={sorted_index}")
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            print(None)
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "night_mode": not target.night_mode,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:toggle_night_mode_at",
        note_id=updated.id,
        night_mode=updated.night_mode,
    )
    self._record_change("Toggle note night mode")
    print("result=<private note>")
    return updated


def _impl_NotesStore_toggle_cannot_one_agent_at(self, sorted_index: int):
    """Toggle the "cannot be done with one agent" mark on the selected note.

    When set, send-to-agent entry points ask for a danger-red confirmation
    before launching. Pure additive metadata: never bumps the document
    schema version and is preserved unchanged by other worktrees (see
    AGENTS.md "Shared Notes Store Compatibility").

    Parameters: self - notes store; sorted_index - position in sorted collection.
    Returns: selected note after the edit, or None for a missing position.
    """
    print(f"self={object.__repr__(self)} sorted_index={sorted_index}")
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            print(None)
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "cannot_one_agent": not target.cannot_one_agent,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:toggle_cannot_one_agent_at",
        note_id=updated.id,
        cannot_one_agent=updated.cannot_one_agent,
    )
    self._record_change("Toggle note cannot-one-agent mark")
    print("result=<private note>")
    return updated


def _impl_NotesStore_toggle_pin_at(self, sorted_index: int):
    """Toggle the pin flag that keeps a note at the top of its active list.

    Pin is the first term of the active sort key: within this collection,
    every pinned note sorts above every unpinned note, while priority,
    deadline/event, project/tag slot, and recency still order notes inside
    each pin band. The flag is pure additive metadata — it never bumps the
    document schema version and is preserved by other worktrees (see
    AGENTS.md "Shared Notes Store Compatibility"). Done and used collections
    do not use pin for ordering.

    Parameters: self - notes store; sorted_index - position in sorted collection.
    Returns: selected note after the edit, or None for a missing position.
    """
    print(f"self={object.__repr__(self)} sorted_index={sorted_index}")
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            print(None)
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "pinned": not target.pinned,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:toggle_pin_at",
        note_id=updated.id,
        pinned=updated.pinned,
    )
    self._record_change("Toggle note pin")
    print("result=<private note>")
    return updated


def _impl_NotesStore_toggle_benched_at(self, sorted_index: int):
    """Toggle the bench flag that sets an in-progress note aside.

    A benched note stays exactly where it is — same collection, same linked
    tmux session, same sort position — but the notes UI folds it out of the
    visible ⚡ In Progress rows and bulk launches (Ctrl+Shift+R) skip it.
    The bench is a deliberate staging shelf, not an archive: nothing is
    retired or moved. The flag is pure additive metadata — it never bumps
    the document schema version and is preserved by other worktrees (see
    AGENTS.md "Shared Notes Store Compatibility").

    Parameters: self - notes store; sorted_index - position in sorted collection.
    Returns: selected note after the edit, or None for a missing position.
    """
    print(f"self={object.__repr__(self)} sorted_index={sorted_index}")
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            print(None)
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "benched": not target.benched,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:toggle_benched_at",
        note_id=updated.id,
        benched=updated.benched,
    )
    self._record_change("Toggle note bench")
    print("result=<private note>")
    return updated


def _impl_NotesStore_sync_github_activity(self):
    """Commit pending GitHub activity through the configured notes sync."""
    self._record_change("Sync GitHub activity")


def _impl_NotesStore_toggle_group_project(self, group_id: str, project_id: str):
    """Add or remove one project from a group's membership list.

    Args:
        group_id: Stable id of the group to update.
        project_id: Stable id of the project to toggle; ignored when unknown.

    Returns:
        The updated group, or ``None`` for an unknown group or project.
    """
    with self._lock:
        document = self._read_document()
        project_ids = {value["id"] for value in document["projects"]}
        if project_id not in project_ids:
            return None
        existing = next(
            (value for value in document["groups"] if value["id"] == group_id),
            None,
        )
        if existing is None:
            return None
        current = list(existing.get("project_ids", []))
        if project_id in current:
            current.remove(project_id)
        else:
            current.append(project_id)
        updated = _facade().GroupEntry(
            id=group_id,
            name=existing["name"],
            project_ids=current,
        )
        document["groups"] = [
            (
                _facade()._merge_record(value, updated.as_dict())
                if value["id"] == group_id
                else value
            )
            for value in document["groups"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:toggle_group_project",
        group_id=group_id,
        project_id=project_id,
        project_ids=current,
    )
    self._record_change("Toggle group project")
    return updated


def _impl_NotesStore_toggle_tag_at(self, sorted_index: int, tag_id: str):
    """Add or remove one tag on the selected note, preserving assignment order.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        tag_id: Stable tag id to toggle; ignored when not a known tag.

    Returns:
        The updated note, or ``None`` when the index is out of range or the
        tag is unknown.
    """
    with self._lock:
        document = self._read_document()
        if tag_id not in {value["id"] for value in document["tags"]}:
            return None
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        current = list(target.tags)
        if tag_id in current:
            current.remove(tag_id)
        else:
            current.append(tag_id)
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "tags": current})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:toggle_tag_at",
        note_id=updated.id,
        tag_id=tag_id,
        tags=current,
    )
    self._record_change("Toggle note tag")
    return updated


