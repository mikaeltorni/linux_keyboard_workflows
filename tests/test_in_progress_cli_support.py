"""Shared helpers for tests/test_in_progress_cli_*.py (split from tests/test_in_progress_cli.py)."""
from __future__ import annotations



import json


import subprocess


from pathlib import Path



import src.notes.in_progress_cli as in_progress_cli


from src.notes.browse_filter import FILTER_NONE, BrowseFilterState, filter_browse_entries


from src.notes.in_progress_cli import add_in_progress_note, mark_in_progress_done


from src.notes.notes_store import MAX_PROJECTS, NotesStore




def _seed_project(path, project_path):
    """Create a project tag whose path can be matched by a terminal launch."""
    store = NotesStore(path=path, collection="in_progress_notes")
    project = store.add_project("Demo", (200, 100, 30))
    store.set_project_path(project.id, str(project_path))
    return project.id




class _ReloadLogger:
    """Capture file_log kwargs from a soft-reload."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict]] = []

    def file_log(self, level, event, **fields):
        self.events.append((level, event, fields))
