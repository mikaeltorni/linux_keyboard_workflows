"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): update2.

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

from .notes_store_TagEntry import TagEntry
from .notes_store_WorkspacePlacement import WorkspacePlacement


def _impl_NotesStore__write_workspace_placement_entry(self, workspace: int, placement: WorkspacePlacement):
    """Persist one workspace placement record."""
    resolved = _facade().normalize_workspace(workspace)
    if resolved is None:
        raise ValueError("workspace must be an integer from 1 through 10")
    with self._lock:
        document = self._read_document()
        placements = document.get("workspace_placements")
        if not isinstance(placements, dict):
            placements = {}
        if placement.monitor is None and placement.tile is None:
            placements.pop(str(resolved), None)
        else:
            payload: dict[str, _facade().Any] = {}
            if placement.monitor is not None:
                payload["monitor"] = placement.monitor
            if placement.tile is not None:
                payload["tile"] = placement.tile
            placements[str(resolved)] = payload
        document["workspace_placements"] = placements
        self._write_document(document)
    self.logger.info(
        "notes_store.py:write_workspace_placement",
        workspace=resolved,
        monitor=placement.monitor,
        tile=placement.tile,
    )
    self._record_change("Update workspace placement")
    return placement


def _impl_NotesStore_write_chronotype_sort(self, enabled: bool):
    """Persist the chronotype sort state so F11 survives a restart.

    Args:
        enabled: ``True`` while the active list is ordered by energy band,
            else ``False``.
    """
    with self._lock:
        document = self._read_document()
        document["chronotype_sort"] = bool(enabled)
        self._write_document(document)
    self.log_entry("notes_store.py:write_chronotype_sort", enabled=bool(enabled))
    self._record_change("Toggle chronotype sort")


def _impl_NotesStore_write_bench_revealed(self, revealed: bool):
    """Persist the bench reveal state so F7 survives a restart.

    Args:
        revealed: ``True`` while benched notes are shown inline, else ``False``.
    """
    with self._lock:
        document = self._read_document()
        document["bench_revealed"] = bool(revealed)
        self._write_document(document)
    self.log_entry("notes_store.py:write_bench_revealed", revealed=bool(revealed))
    self._record_change("Toggle bench reveal")


def _impl_NotesStore_write_browse_filters(self, filters: BrowseFilterState):
    """Persist the active browse-list filter selections."""
    with self._lock:
        document = self._read_document()
        project_ids = {value["id"] for value in document["projects"]}
        tag_ids = {value["id"] for value in document["tags"]}
        group_ids = {value["id"] for value in document["groups"]}
        pruned = _facade().BrowseFilterState.from_dict(filters.as_dict())
        pruned.projects = [item for item in pruned.projects if item in project_ids or item == _facade().FILTER_NONE]
        pruned.groups = [item for item in pruned.groups if item in group_ids or item == _facade().FILTER_NONE]
        pruned.tags = [item for item in pruned.tags if item in tag_ids or item == _facade().FILTER_NONE]
        document["browse_filters"] = pruned.as_dict()
        self._write_document(document)
    self.log_entry(
        "notes_store.py:write_browse_filters",
        projects=pruned.projects,
        groups=pruned.groups,
        tags=pruned.tags,
        harness=pruned.harness,
        model=pruned.model,
        effort=pruned.effort,
    )
    self._record_change("Update browse filters")


def _impl_NotesStore_write_workspace_filter_modes(self, modes: Mapping[int, bool]):
    """Persist the per-workspace Ctrl+W view choices additively.

    Args:
        modes: Workspace number to include-unprojected mapping. Invalid
            workspaces and non-boolean values raise before any write, so
            the shared document is never normalized behind the caller.
    """
    payload: dict[str, bool] = {}
    for workspace, include_unprojected in modes.items():
        resolved = _facade().normalize_workspace(workspace)
        if resolved is None or not isinstance(include_unprojected, bool):
            raise ValueError(
                "workspace filter modes must map workspaces 1-10 to booleans"
            )
        payload[str(resolved)] = include_unprojected
    with self._lock:
        document = self._read_document()
        if payload:
            document["workspace_filter_modes"] = payload
        else:
            document.pop("workspace_filter_modes", None)
        self._write_document(document)
    self.log_entry(
        "notes_store.py:write_workspace_filter_modes",
        workspaces=sorted(payload),
    )
    self._record_change("Update workspace filter views")


def _impl_NotesStore_write_workspace_filter(self, workspace: int, project_ids: set[str]):
    """Persist the project filter for one 1-based workspace.

    An empty selection removes the workspace's entry entirely, restoring
    the unfiltered view. Unknown project ids are pruned before writing.
    """
    resolved = _facade().normalize_workspace(workspace)
    if resolved is None:
        return
    with self._lock:
        document = self._read_document()
        known_ids = {value["id"] for value in document["projects"]}
        kept = sorted(
            value
            for value in project_ids
            if value in known_ids or value == _facade().FILTER_NONE
        )
        filters = document.get("workspace_filters")
        if not isinstance(filters, dict):
            filters = {}
        if kept:
            filters[str(resolved)] = kept
        else:
            filters.pop(str(resolved), None)
        document["workspace_filters"] = filters
        self._write_document(document)
    self.logger.info(
        "notes_store.py:write_workspace_filter",
        workspace=resolved,
        project_ids=kept,
    )
    self._record_change("Update workspace filter")


def _impl_NotesStore_update_tag(self, tag_id: str, *, name: str, color: tuple[int, int, int]):
    """Rename and recolor an existing tag in place.

    Args:
        tag_id: Stable id of the tag to update.
        name: Replacement display name.
        color: Replacement RGB channels, each 0-255.

    Returns:
        The updated tag, or ``None`` for a blank name or unknown id.
    """
    normalized = self._normalize(name)
    _facade()._validate_color(color)
    if not normalized or normalized.casefold() in _facade().RESERVED_SYSTEM_TAGS:
        return None
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["tags"] if value["id"] == tag_id), None
        )
        if existing is None:
            return None
        updated = _facade().TagEntry(id=tag_id, name=normalized, color=tuple(color))
        document["tags"] = [
            (
                _facade()._merge_record(value, updated.as_dict())
                if value["id"] == tag_id
                else value
            )
            for value in document["tags"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_tag", tag_id=tag_id, name=normalized
    )
    self._record_change("Edit tag")
    return updated
