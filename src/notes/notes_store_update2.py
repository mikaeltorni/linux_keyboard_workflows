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


def _impl_NotesStore__validate_document(document: Any):
    """Reject malformed owned fields while tolerating additive metadata.

    Parameters: document - shared notes document to validate.
    Returns: None.
    """
    key = None  # pre-bound: assigned in a loop/branch below
    value = None  # pre-bound: assigned in a loop/branch below
    values = None  # pre-bound: assigned in a loop/branch below
    project_ids, tag_ids, tags, value = _validate_document_0(document)
    value, values, workspace_filters = _validate_document_1(document, project_ids, tag_ids, tags, value)
    key, value, values = _validate_document_2(document, value, values, workspace_filters)
    required = _validate_document_3(document)
    _validate_document_4(document, key, project_ids, required, tag_ids, value, values)
    _validate_document_5(document)


def _validate_document_0(document):
    """Chunk 0 of _impl_NotesStore__validate_document (extracted per SRP).

    Parameters: document.
    Returns: project_ids, tag_ids, tags, value.
    """
    value = None  # pre-bound: assigned in a loop/branch below
    print(f"document=<private> type={type(document).__name__}", file=_facade().sys.stderr)
    if not isinstance(document, dict):
        raise ValueError("notes JSON document must be an object")
    projects = document.get("projects")
    if not isinstance(projects, list) or len(projects) > _facade().MAX_PROJECTS:
        raise ValueError(
            f"notes JSON field 'projects' must be a list of at most {_facade().MAX_PROJECTS} projects"
        )
    project_ids: set[str] = set()
    for value in projects:
        if not isinstance(value, dict) or not {
            "id", "name", "color"
        } <= set(value):
            raise ValueError("notes JSON field 'projects' contains an invalid project")
        if not isinstance(value["id"], str) or not isinstance(value["name"], str):
            raise ValueError("notes JSON project id and name must be strings")
        if "path" in value and not isinstance(value["path"], str):
            raise ValueError("notes JSON project path must be a string")
        if "hidden" in value and not isinstance(value["hidden"], bool):
            raise ValueError("notes JSON project hidden must be a boolean")
        if "workspace" in value:
            _facade().normalize_workspace(value["workspace"])
        _facade()._validate_color(value["color"])
        if value["id"] in project_ids:
            raise ValueError("notes JSON field 'projects' contains a duplicate id")
        project_ids.add(value["id"])
    presets = document.get("agent_presets")
    if not isinstance(presets, list):
        raise ValueError("notes JSON field 'agent_presets' must be a list")
    preset_ids: set[str] = set()
    for value in presets:
        if not isinstance(value, dict) or not {
            "id", "harness", "model", "effort"
        } <= set(value):
            raise ValueError("notes JSON field 'agent_presets' contains an invalid preset")
        if not isinstance(value["id"], str) or value["id"] in preset_ids:
            raise ValueError("notes JSON agent preset id must be a unique string")
        preset_ids.add(value["id"])
        _facade()._validate_agent_preset(value["harness"], value["model"], value["effort"])
    tags = document.get("tags")
    if not isinstance(tags, list) or len(tags) > _facade().MAX_TAGS:
        raise ValueError(
            f"notes JSON field 'tags' must be a list of at most {_facade().MAX_TAGS} tags"
        )
    tag_ids: set[str] = set()
    return project_ids, tag_ids, tags, value



def _validate_document_1(document, project_ids, tag_ids, tags, value):
    """Chunk 1 of _impl_NotesStore__validate_document (extracted per SRP).

    Parameters: document, project_ids, tag_ids, tags, value.
    Returns: value, values, workspace_filters.
    """
    value = None  # pre-bound: assigned in a loop/branch below
    values = None  # pre-bound: assigned in a loop/branch below
    for value in tags:
        if not isinstance(value, dict) or not {
            "id", "name", "color"
        } <= set(value):
            raise ValueError("notes JSON field 'tags' contains an invalid tag")
        if not isinstance(value["id"], str) or not isinstance(value["name"], str):
            raise ValueError("notes JSON tag id and name must be strings")
        _facade()._validate_color(value["color"])
        if value["id"] in tag_ids:
            raise ValueError("notes JSON field 'tags' contains a duplicate id")
        tag_ids.add(value["id"])
    groups = document.get("groups")
    if not isinstance(groups, list):
        raise ValueError("notes JSON field 'groups' must be a list")
    group_ids: set[str] = set()
    for value in groups:
        if not isinstance(value, dict) or not {
            "id", "name", "project_ids"
        } <= set(value):
            raise ValueError("notes JSON field 'groups' contains an invalid group")
        if not isinstance(value["id"], str) or not isinstance(value["name"], str):
            raise ValueError("notes JSON group id and name must be strings")
        member_ids = value["project_ids"]
        if not isinstance(member_ids, list) or not all(
            isinstance(project_id, str) and project_id in project_ids
            for project_id in member_ids
        ):
            raise ValueError(
                "notes JSON field 'groups' references an unknown or malformed project"
            )
        if value["id"] in group_ids:
            raise ValueError("notes JSON field 'groups' contains a duplicate id")
        group_ids.add(value["id"])
    browse_filters = document.get("browse_filters")
    if not isinstance(browse_filters, dict):
        raise ValueError("notes JSON field 'browse_filters' must be an object")
    if not set(_facade().FILTER_CATEGORIES) <= set(browse_filters):
        raise ValueError("notes JSON field 'browse_filters' has invalid keys")
    for category in _facade().FILTER_CATEGORIES:
        values = browse_filters[category]
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in values
        ):
            raise ValueError(
                f"notes JSON field 'browse_filters.{category}' must be a string list"
            )
    workspace_filters = document.get("workspace_filters", {})
    return value, values, workspace_filters



def _validate_document_2(document, value, values, workspace_filters):
    """Chunk 2 of _impl_NotesStore__validate_document (extracted per SRP).

    Parameters: document, value, values, workspace_filters.
    Returns: key, value, values.
    """
    key = None  # pre-bound: assigned in a loop/branch below
    value = None  # pre-bound: assigned in a loop/branch below
    values = None  # pre-bound: assigned in a loop/branch below
    if not isinstance(workspace_filters, dict):
        raise ValueError(
            "notes JSON field 'workspace_filters' must be an object"
        )
    for key, values in workspace_filters.items():
        if not isinstance(key, str) or not key.isdigit():
            raise ValueError(
                "notes JSON field 'workspace_filters' keys must be workspace numbers"
            )
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in values
        ):
            raise ValueError(
                "notes JSON field 'workspace_filters' values must be lists of "
                "project ids"
            )
    workspace_placements = document.get("workspace_placements", {})
    if not isinstance(workspace_placements, dict):
        raise ValueError(
            "notes JSON field 'workspace_placements' must be an object"
        )
    for key, value in workspace_placements.items():
        if not isinstance(key, str) or not key.isdigit():
            raise ValueError(
                "notes JSON field 'workspace_placements' keys must be workspace numbers"
            )
        if not isinstance(value, dict):
            raise ValueError(
                "notes JSON field 'workspace_placements' values must be objects"
            )
        if "monitor" in value:
            _facade().normalize_monitor(value["monitor"])
        if "tile" in value:
            _facade().normalize_tile_mode(value["tile"])
    return key, value, values



def _validate_document_3(document):
    """Chunk 3 of _impl_NotesStore__validate_document (extracted per SRP).

    Parameters: document.
    Returns: required.
    """
    required = {
        "id",
        "text",
        "created_at",
        "deadline",
        "notify",
        "notified_at",
        "priority",
        "project",
        "event_date",
        "notify_before",
        "daily",
        "daily_done_at",
        "tags",
        "agent_harness",
        "agent_model",
        "agent_effort",
        "blocked_on",
        "schedule_duration",
        "schedule_started_at",
        "images",
    }
    return required



def _validate_document_4(document, key, project_ids, required, tag_ids, value, values):
    """Chunk 4 of _impl_NotesStore__validate_document (extracted per SRP).

    Parameters: document, key, project_ids, required, tag_ids, value, values.
    Returns: None.
    """
    for name in _facade().COLLECTIONS:
        values = document.get(name)
        if not isinstance(values, list):
            raise ValueError(f"notes JSON field {name!r} must be a list")
        for value in values:
            if not isinstance(value, dict) or not required <= set(value):
                raise ValueError(f"notes JSON field {name!r} contains an invalid note")
            if not all(isinstance(value[key], str) for key in ("id", "text", "created_at")):
                raise ValueError(f"notes JSON field {name!r} contains invalid text metadata")
            if not isinstance(value["notify"], bool):
                raise ValueError(f"notes JSON field {name!r} contains invalid notify state")
            if not isinstance(value["daily"], bool):
                raise ValueError(f"notes JSON field {name!r} contains invalid daily state")
            if value["agent_harness"] is not None and not isinstance(value["agent_harness"], str):
                raise ValueError(f"notes JSON field {name!r} contains invalid agent_harness")
            if value["agent_model"] is not None and not isinstance(value["agent_model"], str):
                raise ValueError(f"notes JSON field {name!r} contains invalid agent_model")
            if value.get("agent_codex_instance") is not None and (
                not isinstance(value["agent_codex_instance"], int)
                or isinstance(value["agent_codex_instance"], bool)
                or value["agent_codex_instance"] < 1
            ):
                raise ValueError(
                    f"notes JSON field {name!r} contains invalid agent_codex_instance"
                )
            # ``agent_task`` is additive metadata: absent in older
            # documents, so validated only when present.
            if value.get("agent_task") is not None and not isinstance(value["agent_task"], str):
                raise ValueError(f"notes JSON field {name!r} contains invalid agent_task")
            # ``agent_worktree`` is additive metadata: absent in older
            # documents, so validated only when present.
            if value.get("agent_worktree") is not None and not isinstance(
                value["agent_worktree"], str
            ):
                raise ValueError(f"notes JSON field {name!r} contains invalid agent_worktree")
            # ``dispatch_skills`` is additive metadata: absent in older
            # documents, so validated only when present.
            if "dispatch_skills" in value and (
                not isinstance(value["dispatch_skills"], list)
                or not all(
                    isinstance(skill, str) and skill.strip()
                    for skill in value["dispatch_skills"]
                )
            ):
                raise ValueError(
                    f"notes JSON field {name!r} contains invalid dispatch_skills"
                )
            # ``system_tags`` is additive internal metadata: accept future
            # non-blank labels so older checkouts preserve newer tags.
            if "system_tags" in value and (
                not isinstance(value["system_tags"], list)
                or not all(
                    isinstance(tag, str) and tag.strip()
                    for tag in value["system_tags"]
                )
            ):
                raise ValueError(
                    f"notes JSON field {name!r} contains invalid system_tags"
                )
            # ``original_text`` is additive metadata: absent in older
            # documents, so validated only when present.
            if value.get("original_text") is not None and not isinstance(
                value["original_text"], str
            ):
                raise ValueError(f"notes JSON field {name!r} contains invalid original_text")
            # ``chronotype`` is additive metadata: absent in older
            # documents, so validated only when present.
            if (
                value.get("chronotype") is not None
                and value["chronotype"] not in _facade().CHRONOTYPES
            ):
                raise ValueError(f"notes JSON field {name!r} contains invalid chronotype")
            if value["agent_effort"] is not None and value["agent_effort"] not in _facade()._AGENT_EFFORT_LEVELS:
                raise ValueError(f"notes JSON field {name!r} contains invalid agent_effort")
            if value["blocked_on"] is not None and not isinstance(value["blocked_on"], str):
                raise ValueError(f"notes JSON field {name!r} contains invalid blocked_on")
            if name != "blocked_notes" and value["blocked_on"] is not None:
                raise ValueError(
                    f"notes JSON field {name!r} contains a chain link outside blocked_notes"
                )
            if value["schedule_duration"] is not None:
                _facade()._parse_notify_before(value["schedule_duration"])
            if value["schedule_started_at"] is not None and not isinstance(value["schedule_started_at"], str):
                raise ValueError(f"notes JSON field {name!r} contains invalid schedule_started_at")
            if value["blocked_on"] is not None and value["schedule_started_at"] is not None:
                raise ValueError(f"blocked schedule {name!r} must stay frozen")
            if not isinstance(value["images"], list) or not all(
                _facade()._valid_image_name(image) for image in value["images"]
            ):
                raise ValueError(f"notes JSON field {name!r} contains invalid image attachments")
            if value["priority"] is not None and value["priority"] not in _facade().PRIORITIES:
                raise ValueError(f"notes JSON field {name!r} contains an invalid priority")
            if value["project"] is not None and value["project"] not in project_ids:
                raise ValueError(f"notes JSON field {name!r} references an unknown project")
            if not isinstance(value["tags"], list) or not all(
                isinstance(tag, str) and tag in tag_ids for tag in value["tags"]
            ):
                raise ValueError(f"notes JSON field {name!r} references an unknown or malformed tag")
            _facade()._parse_datetime(value["created_at"])
            for key in ("deadline", "notified_at", "event_date", "daily_done_at"):
                if value[key] is not None:
                    if not isinstance(value[key], str):
                        raise ValueError(f"notes JSON field {name!r} contains invalid {key}")
                    _facade()._parse_datetime(value[key])
            if value["notify_before"] is not None:
                if not isinstance(value["notify_before"], str):
                    raise ValueError(
                        f"notes JSON field {name!r} contains invalid notify_before"
                    )
                _facade()._parse_notify_before(value["notify_before"])
            if value["event_date"] is not None and value["deadline"] is not None:
                raise ValueError(
                    f"notes JSON field {name!r} contains an event with a deadline"
                )



def _validate_document_5(document):
    """Chunk 5 of _impl_NotesStore__validate_document (extracted per SRP).

    Parameters: document.
    Returns: None.
    """
    print(None, file=_facade().sys.stderr)



