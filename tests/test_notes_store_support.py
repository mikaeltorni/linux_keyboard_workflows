"""Shared helpers for tests/test_notes_store_*.py (split from tests/test_notes_store.py)."""



import json


from concurrent.futures import ThreadPoolExecutor


import subprocess


import sys


import threading


import pytest


from datetime import datetime, timedelta, timezone


from pathlib import Path



from src.notes import notes_store


from src.notes.browse_filter import BrowseFilterState, FILTER_NONE


from src.notes.notes_store import (
    CHRONOTYPES,
    TRANSFER_NOTE_SYSTEM_TAG,
    AgentPreset,
    NotesStore,
    ProjectCompletion,
    SCHEMA_VERSION,
    chain_note_after,
    current_chronotype,
    normalize_project_label,
    sort_by_chronotype,
    sort_by_last_edited,
)


from src.notes.workflow_notifier import (
    CORNER,
    DONE_RGB,
    WorkflowNotifier,
    format_done_notification_body,
    format_in_progress_notification_body,
)


from src.overlay.notes_display import format_progress_bar


from tests.test_workflow_notifier import RecordingOverlay




def _store(tmp_path):
    return NotesStore(path=tmp_path / "notes.json", collection="current_notes")




def _seed_active(path, texts_with_created):
    """Write a v8 current_notes document with controlled creation timestamps."""
    notes = [
        {
            "id": f"{i:032d}",
            "text": text,
            "created_at": created,
            "deadline": None,
            "notify": True,
            "notified_at": None,
            "priority": None,
            "project": None,
            "event_date": None,
            "notify_before": None,
            "daily": False,
            "daily_done_at": None,
            "tags": [],
        }
        for i, (text, created) in enumerate(texts_with_created)
    ]
    document = {
        "version": 9,
        "current_notes": notes,
        "used_notes": [],
        "done_notes": [],
        "projects": [],
        "tags": [],
    }
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")




def _stored_note(tmp_path, text):
    """Persist one note and return its stored :class:`NoteEntry`.

    ``format_done_notification_body`` renders a whole note (title, text and
    metadata lines), so its tests need a real entry rather than bare text.

    Args:
        tmp_path: Per-test directory holding the notes document.
        text: Note text to store.

    Returns:
        The stored note entry.
    """
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add(text)
    return next(entry for entry in store.read_entries_sorted() if entry.text == text)




def _local(hour):
    """Return a local-time instant at ``hour`` on a fixed day, for band tests."""
    return datetime(2026, 3, 4, hour, 30).astimezone()
