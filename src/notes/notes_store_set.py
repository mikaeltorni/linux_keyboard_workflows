"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): set.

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
from .duplicate_detection import (
    DEFAULT_MIN_REPORT_SCORE as DUPLICATE_MIN_REPORT_SCORE,
    DEFAULT_RANK_LIMIT as DUPLICATE_RANK_LIMIT,
    DEFAULT_THRESHOLD as DUPLICATE_THRESHOLD,
    find_near_duplicates as _find_near_duplicates,
    rank_similar as _rank_similar,
    similarity as _text_similarity,
)
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

import importlib as _importlib


def _facade():
    """Return the facade module notes.notes_store (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.notes_store module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_store')

from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectEntry import ProjectEntry


def _impl_NotesStore_set_project_hidden(self, project_id: str, hidden: bool):
    """Toggle whether a project is hidden from the completion footer.

    Hidden projects stay listed (dimmed) in the project submenu and keep
    their quick-assign slot, so notes already tagged with the project keep
    their tag and remain filterable. They simply stop appearing in the
    bottom-of-screen project completion bars on the main notes browse list.
    Bound to the stable project id so the state survives renames/reorders.

    Args:
        project_id: Stable id of the project to update.
        hidden: ``True`` to hide the project from the footer, ``False`` to
            show it again.

    Returns:
        The updated project, or ``None`` for an unknown id.
    """
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            return None
        updated = _facade().ProjectEntry(
            id=project_id,
            name=existing["name"],
            color=tuple(existing["color"]),
            path=existing.get("path"),
            hidden=bool(hidden),
            workspace=_facade().normalize_workspace(existing.get("workspace")),
            vibe=bool(existing.get("vibe", False)),
            cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
            label=_facade().normalize_project_label(existing.get("label")),
        )
        document["projects"] = [
            (
                _facade()._merge_record(
                    value,
                    updated.as_dict(),
                    clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                )
                if value["id"] == project_id
                else value
            )
            for value in document["projects"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_hidden",
        project_id=project_id,
        hidden=updated.hidden,
    )
    self._record_change("Toggle project hidden")
    return updated


def _impl_NotesStore_set_project_vibe(self, project_id: str, vibe: bool, *, override_public: bool=False):
    """Toggle or set the vibe-mode flag of a project tag.

    A vibe-mode project suppresses the § + Right code review for its live
    sessions unless the user forces a review with Ctrl. The flag is rendered
    as a leading "VIBE MODE" tag in the project name inside the projects
    submenu so it is unmistakable. Bound to the stable project id so the
    state survives renames and reorders.

    A verified PUBLIC GitHub repository never enters vibe mode silently:
    enabling it raises ``ValueError`` unless the repository-local consent
    (``phraseautomation.autoPushPublic`` matching the remote slug) is
    already present or ``override_public`` is given, which writes that
    destination-pinned consent into the repo config first. Disabling vibe
    mode is always allowed. ``read_projects`` applies the same rule on
    read, so a legacy document value cannot enable it either.

    Args:
        project_id: Stable id of the project to update.
        vibe: ``True`` to enable vibe mode, ``False`` to disable it.
        override_public: Explicit consent for a PUBLIC repo; writes the
            autoPushPublic git config before enabling vibe mode.

    Returns:
        The updated project, or ``None`` for an unknown id.
    """
    print(f"self={object.__repr__(self)} project_id={project_id} vibe={vibe} override_public={override_public}")
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            print(None)
            return None
        if vibe and existing.get("path"):
            from .vibe_auto_push import grant_public_vibe_consent, public_vibe_blocked

            if public_vibe_blocked(existing["path"]):
                if not override_public:
                    raise ValueError(
                        f"public repository {existing['path']} cannot enter vibe mode"
                        " without an explicit override (Shift+V in the project menu)"
                    )
                grant_public_vibe_consent(existing["path"])
        updated = _facade().ProjectEntry(
            id=project_id,
            name=existing["name"],
            color=tuple(existing["color"]),
            path=existing.get("path"),
            hidden=bool(existing.get("hidden", False)),
            workspace=_facade().normalize_workspace(existing.get("workspace")),
            vibe=bool(vibe),
            cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
            label=_facade().normalize_project_label(existing.get("label")),
        )
        document["projects"] = [
            (
                _facade()._merge_record(
                    value,
                    updated.as_dict(),
                    clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                )
                if value["id"] == project_id
                else value
            )
            for value in document["projects"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_vibe",
        project_id=project_id,
        vibe=updated.vibe,
    )
    self._record_change("Toggle project vibe mode")
    print(updated)
    return updated


def _impl_NotesStore_set_project_cannot_one_agent(self, project_id: str, cannot_one_agent: bool):
    """Toggle or set the project-wide cannot-one-agent default.

    When True, every note tagged with this project inherits the robot+stop
    mark and the red send-to-agent confirmation. Per-note toggles are
    blocked while the default is on (the UI shows a silent info popup).
    Pure additive metadata: never bumps schema version.

    Args:
        project_id: Stable id of the project to update.
        cannot_one_agent: ``True`` to enable the default, ``False`` to clear.

    Returns:
        The updated project, or ``None`` for an unknown id.
    """
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            return None
        updated = _facade().ProjectEntry(
            id=project_id,
            name=existing["name"],
            color=tuple(existing["color"]),
            path=existing.get("path"),
            hidden=bool(existing.get("hidden", False)),
            workspace=_facade().normalize_workspace(existing.get("workspace")),
            vibe=bool(existing.get("vibe", False)),
            cannot_one_agent=bool(cannot_one_agent),
            label=_facade().normalize_project_label(existing.get("label")),
        )
        document["projects"] = [
            (
                _facade()._merge_record(
                    value,
                    updated.as_dict(),
                    clear_missing=(
                        "path", "hidden", "workspace", "vibe", "cannot_one_agent"
                    ),
                )
                if value["id"] == project_id
                else value
            )
            for value in document["projects"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_cannot_one_agent",
        project_id=project_id,
        cannot_one_agent=updated.cannot_one_agent,
    )
    self._record_change("Toggle project cannot-one-agent default")
    return updated


def _impl_NotesStore_set_project_codex_instance(self, project_id: str, instance_id: int | None):
    """Set a project's Codex launch default; None restores ACC's default.

    Args:
        project_id: Stable project identifier.
        instance_id: Positive registered CX id, or None to clear.

    Unknown shared-document fields and legacy version metadata are preserved.
    Availability is checked by the picker, since other machines may have
    different account registries.
    """
    if instance_id is not None and (type(instance_id) is not int or instance_id < 1):
        raise ValueError("Codex instance id must be a positive integer or None")
    with self._lock:
        document = self._read_document()
        target = next((p for p in document["projects"] if p["id"] == project_id), None)
        if target is None:
            return None
        if target.get("agent_codex_instance") == instance_id:
            return _facade()._project_from_value(target)
        if instance_id is None:
            target.pop("agent_codex_instance", None)
        else:
            target["agent_codex_instance"] = instance_id
        updated = _facade()._project_from_value(target)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_codex_instance",
        project_id=project_id, instance_id=instance_id,
    )
    self._record_change("Set project Codex account default")
    return updated


def _impl_NotesStore_set_project_at(self, sorted_index: int, project_id: str | None):
    """Tag or untag the selected note with a project.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        project_id: Stable project id, or ``None`` to clear the tag.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    with self._lock:
        document = self._read_document()
        if project_id is not None and project_id not in {
            value["id"] for value in document["projects"]
        }:
            return None
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "project": project_id})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_at",
        note_id=updated.id,
        project_id=project_id,
    )
    self._record_change("Tag note project")
    return updated


def _impl_NotesStore_set_tags_at(self, sorted_index: int, tag_ids: list[str]):
    """Set the selected note's complete tag list (tags not present are cleared).

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        tag_ids: Full list of stable tag ids; unknown ids are dropped and
            duplicates are collapsed, preserving first-seen order.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    with self._lock:
        document = self._read_document()
        known = {value["id"] for value in document["tags"]}
        seen: set[str] = set()
        ordered: list[str] = []
        for tag_id in tag_ids:
            if tag_id in known and tag_id not in seen:
                seen.add(tag_id)
                ordered.append(tag_id)
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "tags": ordered})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_tags_at",
        note_id=updated.id,
        tags=ordered,
    )
    self._record_change("Set note tags")
    return updated


def _impl_NotesStore_set_daily_at(self, sorted_index: int, daily: bool):
    """Set or clear the daily flag on the selected note.

    Clearing the flag also clears any recorded ``daily_done_at``.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        daily: Whether the note should be a recurring daily task.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "daily": daily,
                "daily_done_at": target.daily_done_at if daily else None,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_daily_at", note_id=updated.id, daily=updated.daily
    )
    self._record_change("Set note daily flag")
    return updated


def _impl_NotesStore_set_agent_worktree_at(self, sorted_index: int, worktree: str | None):
    """Assign or clear the work-in-progress worktree on the selected note.

    The path points a fresh agent launch at the git worktree already
    holding a partial attempt (see AGENTS.md "Shared Notes Store
    Compatibility" — the field is additive metadata).

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        worktree: Absolute worktree path, or ``None`` to clear it.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{**_facade().asdict(target), "agent_worktree": worktree or None}
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_agent_worktree_at",
        note_id=updated.id,
        worktree=updated.agent_worktree,
    )
    self._record_change("Assign note worktree")
    return updated


def _impl_NotesStore_set_agent_transferred_at(self, sorted_index: int, transferred: bool=True):
    """Mark (or clear) the worktree-transfer flag on the selected note.

    After a successful Shift+Enter / ACC transfer the source note keeps
    this flag so its badge shows TRANSFERRED and mark-done archives it
    instead of moving it to ``done_notes``.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        transferred: ``True`` when the note was transferred.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        system_tags = _facade()._transfer_system_tags(target.system_tags, transferred)
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "agent_transferred": bool(transferred),
                "system_tags": system_tags,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_agent_transferred_at",
        note_id=updated.id,
        transferred=updated.agent_transferred,
    )
    self._record_change("Mark note transferred")
    return updated


def _impl_NotesStore_set_agent_transferred_by_id(self, note_id: str, transferred: bool=True):
    """Mark (or clear) transfer status by stable note id.

    Args:
        note_id: Stable id of the note to update.
        transferred: ``True`` when the note was transferred.

    Returns:
        The updated note, or ``None`` when the id is unknown.
    """
    wanted = (note_id or "").strip()
    if not wanted:
        return None
    with self._lock:
        document = self._read_document()
        for index, value in enumerate(document.get(self.collection, [])):
            if not isinstance(value, dict):
                continue
            if str(value.get("id") or "") != wanted:
                continue
            target = _facade()._note_entry_from_value(value)
            system_tags = _facade()._transfer_system_tags(
                target.system_tags, transferred
            )
            updated = _facade().NoteEntry(
                **{
                    **_facade().asdict(target),
                    "agent_transferred": bool(transferred),
                    "system_tags": system_tags,
                }
            )
            document[self.collection][index] = _facade()._merge_record(
                value, _facade().asdict(updated)
            )
            self._write_document(document)
            self.logger.info(
                "notes_store.py:set_agent_transferred_by_id",
                note_id=updated.id,
                transferred=updated.agent_transferred,
            )
            self._record_change("Mark note transferred")
            return updated
    return None


