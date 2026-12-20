"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): transfer.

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


def _valid_image_name(name: object) -> bool:
    """Return whether ``name`` is a private UUID image attachment basename."""
    if not isinstance(name, str):
        return False
    path = _facade().Path(name)
    return (
        bool(name)
        and path.name == name
        and path.suffix.lower() in {".png", ".jpg", ".gif", ".webp", ".bmp"}
        and len(path.stem) == 32
    )

def _transfer_system_tags(tags: Iterable[str], transferred: bool) -> list[str]:
    """Toggle the reserved transfer tag while preserving future system tags."""
    ordered = [
        tag for tag in tags if tag.casefold() != _facade().TRANSFER_NOTE_SYSTEM_TAG
    ]
    if transferred:
        ordered.append(_facade().TRANSFER_NOTE_SYSTEM_TAG)
    return ordered

def _validate_metadata(
    *, notify: bool, priority: str | None, project: str | None = None,
    tags: list[str] | None = None,
    agent_harness: str | None = None, agent_model: str | None = None,
    agent_effort: str | None = None,
    chronotype: str | None = None,
) -> None:
    """Reject invalid notification, priority, project, tag, and agent values before persistence."""
    if not isinstance(notify, bool):
        raise ValueError("note notify state must be a boolean")
    if priority is not None and priority not in _facade().PRIORITIES:
        raise ValueError(f"unknown note priority: {priority!r}")
    if project is not None and not isinstance(project, str):
        raise ValueError("note project must be a stable project id string")
    if tags is not None and (not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)):
        raise ValueError("note tags must be a list of stable tag id strings")
    if agent_harness is not None and not isinstance(agent_harness, str):
        raise ValueError("note agent_harness must be a launcher string")
    if agent_model is not None and not isinstance(agent_model, str):
        raise ValueError("note agent_model must be a model id string")
    if agent_effort is not None and agent_effort not in _facade()._AGENT_EFFORT_LEVELS:
        raise ValueError(f"unknown note agent_effort: {agent_effort!r}")
    if chronotype is not None and chronotype not in _facade().CHRONOTYPES:
        raise ValueError(f"unknown note chronotype: {chronotype!r}")

def _validate_agent_preset(
    harness: str, model: str | None, effort: str | None
) -> None:
    """Validate the reusable subset of a note's agent launch configuration."""
    if not isinstance(harness, str) or not harness:
        raise ValueError("agent preset harness must be a non-empty launcher string")
    _facade()._validate_metadata(
        notify=True,
        priority=None,
        agent_harness=harness,
        agent_model=model,
        agent_effort=effort,
    )

def _validate_color(color: Any) -> None:
    """Reject anything but three integer RGB channels within 0-255."""
    if (
        not isinstance(color, (list, tuple))
        or len(color) != 3
        or not all(isinstance(channel, int) and not isinstance(channel, bool) for channel in color)
        or not all(0 <= channel <= 255 for channel in color)
    ):
        raise ValueError("project color must be three integers between 0 and 255")

