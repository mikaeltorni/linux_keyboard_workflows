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
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_store")

from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectEntry import ProjectEntry


def _impl_NotesStore_set_project_hidden(self, project_id: str, hidden: bool):
    """Toggle whether a project is hidden from the completion footer.
    Parameters: self - notes store; project_id - project identifier; hidden - footer visibility flag.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> hidden={hidden}", file=sys.stderr)
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_vibe(self, project_id: str, vibe: bool, *, override_public: bool=False):
    """Toggle or set the vibe-mode flag of a project tag.
    Parameters: self - notes store; project_id - project identifier; vibe - vibe mode flag; override_public - explicit public repository consent.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> vibe={vibe} override_public={override_public}", file=sys.stderr)
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_cannot_one_agent(self, project_id: str, cannot_one_agent: bool):
    """Toggle or set the project-wide cannot-one-agent default.
    Parameters: self - notes store; project_id - project identifier; cannot_one_agent - require multiple agents.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> cannot_one_agent={cannot_one_agent}", file=sys.stderr)
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_codex_instance(self, project_id: str, instance_id: int | None):
    """Set a project's Codex launch default where None restores ACC's default.
    Parameters: self - notes store; project_id - project identifier; instance_id - account identifier or None.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> instance_id={instance_id}", file=sys.stderr)
    if instance_id is not None and (type(instance_id) is not int or instance_id < 1):
        raise ValueError("Codex instance id must be a positive integer or None")
    with self._lock:
        document = self._read_document()
        target = next((p for p in document["projects"] if p["id"] == project_id), None)
        if target is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
            return None
        if target.get("agent_codex_instance") == instance_id:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_at(self, sorted_index: int, project_id: str | None):
    """Tag or untag the selected note with a project.
    Parameters: self - notes store; sorted_index - visible note index; project_id - project identifier.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} project_id=<private>", file=sys.stderr)
    with self._lock:
        document = self._read_document()
        if project_id is not None and project_id not in {
            value["id"] for value in document["projects"]
        }:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
            return None
        target = self._entry_at(document, sorted_index)
        if target is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_tags_at(self, sorted_index: int, tag_ids: list[str]):
    """Set the selected note's complete tag list (tags not present are cleared).
    Parameters: self - notes store; sorted_index - visible note index; tag_ids - ordered tag identifiers.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} tag_ids=<private>", file=sys.stderr)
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
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_daily_at(self, sorted_index: int, daily: bool):
    """Set or clear the daily flag on the selected note.
    Parameters: self - notes store; sorted_index - visible note index; daily - daily flag.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} daily={daily}", file=sys.stderr)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_agent_worktree_at(self, sorted_index: int, worktree: str | None):
    """Assign or clear the work-in-progress worktree on the selected note.
    Parameters: self - notes store; sorted_index - visible note index; worktree - checkout path or None.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} worktree=<private>", file=sys.stderr)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_agent_transferred_at(self, sorted_index: int, transferred: bool=True):
    """Mark (or clear) the worktree-transfer flag on the selected note.
    Parameters: self - notes store; sorted_index - visible note index; transferred - transfer status.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} transferred={transferred}", file=sys.stderr)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_agent_transferred_by_id(self, note_id: str, transferred: bool=True):
    """Mark (or clear) transfer status by stable note id.
    Parameters: self - notes store; note_id - stable note identifier; transferred - transfer status.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> note_id=<private> transferred={transferred}", file=sys.stderr)
    wanted = (note_id or "").strip()
    if not wanted:
        if not threading.current_thread().daemon:
            print("result=<private record>", file=sys.stderr)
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
            if not threading.current_thread().daemon:
                print("result=<private record>", file=sys.stderr)
            return updated
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return None


