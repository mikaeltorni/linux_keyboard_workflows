"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): write.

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


def _impl_NotesStore__write_document(self, document: dict[str, Any], *, validate: bool=True):
    """Validate and atomically replace the shared JSON document.

    The ``validate`` flag is disabled while the migration chain writes
    intermediate documents (which are not yet at :data:`SCHEMA_VERSION`),
    since final-schema validation would reject a partially migrated note.
    Parameters: self - store instance; document - notes and project metadata; validate - whether this is a final-schema write.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} document=<private> validate={validate}", file=_facade().sys.stderr)
    if validate:
        self._validate_document(document)
        _facade().persist_projects(document, str(self.path))
    self.path.parent.mkdir(parents=True, exist_ok=True)
    payload = _facade().json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    handle = _facade().tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=str(self.path.parent),
        prefix=f".{self.path.name}.",
        suffix=".tmp",
        delete=False,
    )
    try:
        handle.write(payload)
        handle.flush()
        _facade().os.fsync(handle.fileno())
    finally:
        handle.close()
    _facade().os.replace(handle.name, self.path)
    self._remember_document(document)
    print(None, file=_facade().sys.stderr)


