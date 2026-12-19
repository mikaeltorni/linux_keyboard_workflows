"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): ProjectEntry.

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


@dataclass(frozen=True)
class ProjectEntry:
    """One project tag: a stable id, a display name, and an RGB color.

    The list position inside the shared document's ``projects`` section is
    meaningful: it is the 1-10 quick-assign number shown in the project
    submenu, and Alt+Up/Down reordering rewrites that position.
    """

    id: str
    name: str
    color: tuple[int, int, int]
    # Absolute path of the git repository this project tag points at, used by
    # the Enter "send note to a coding agent" flow to pick the working
    # directory. ``None`` until the user tags a repo from the project submenu.
    path: str | None = None
    # When True the project is hidden from the bottom completion footer of the
    # main notes browse list but stays listed (dimmed) in the project submenu
    # so its slot digit and tagged notes are preserved. Bound to the stable id
    # so it survives reorders and renames.
    hidden: bool = False
    # Optional 1-based GNOME workspace where agent terminals for this project
    # should open. ``None`` preserves the legacy unassigned behavior.
    workspace: int | None = None
    # When True the project is in "vibe mode": the § + Right code review is
    # suppressed for its sessions unless the user holds Ctrl to force a review.
    # The flag is rendered as a leading "VIBE MODE" tag in the project name so
    # it is unmistakable inside the projects submenu. Persisted, additive, and
    # preserved by sibling worktrees that do not know the flag.
    vibe: bool = False
    # When True every note tagged with this project inherits the "cannot be
    # done with one agent" mark (robot+stop badge + red send confirmation).
    # Per-note toggles are blocked while this default is on. Purely additive
    # metadata (see AGENTS.md "Shared Notes Store Compatibility").
    cannot_one_agent: bool = False
    # Optional short external tag (e.g. "ACC" for Agent Command Center) shown
    # immediately left of the project's color square in the projects submenu,
    # rendered in the same project color. It is free text the user types in the
    # project config editor. Empty preserves the legacy square-only look.
    # Persisted, additive, and preserved by sibling worktrees unaware of it.
    label: str = ""
    # Launch default inherited only by Codex notes without an explicit override.
    agent_codex_instance: int | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON representation with the color as a plain list."""
        value: dict[str, _facade().Any] = {"id": self.id, "name": self.name, "color": list(self.color)}
        if self.path is not None:
            value["path"] = self.path
        if self.hidden:
            value["hidden"] = True
        if self.workspace is not None:
            value["workspace"] = self.workspace
        if self.vibe:
            value["vibe"] = True
        if self.cannot_one_agent:
            value["cannot_one_agent"] = True
        if self.label:
            value["label"] = self.label
        if self.agent_codex_instance is not None:
            value["agent_codex_instance"] = self.agent_codex_instance
        return value

