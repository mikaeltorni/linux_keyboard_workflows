"""Tests for per-workspace monitor/tile persistence in the notes store."""

from __future__ import annotations

import pytest

from src.notes.notes_store import NotesStore, SCHEMA_VERSION


def test_workspace_placement_round_trips_monitor_and_tile(tmp_path):
    store = NotesStore(tmp_path / "notes.json")

    store.set_workspace_monitor(7, 3)
    store.set_workspace_tile(7, "left")

    placement = store.read_workspace_placement(7)
    assert placement.monitor == 3
    assert placement.tile == "left"

    reloaded = NotesStore(tmp_path / "notes.json")
    again = reloaded.read_workspace_placement(7)
    assert again.monitor == 3
    assert again.tile == "left"


def test_workspace_placement_rejects_invalid_values(tmp_path):
    store = NotesStore(tmp_path / "notes.json")

    with pytest.raises(ValueError):
        store.set_workspace_monitor(7, 0)
    with pytest.raises(ValueError):
        store.set_workspace_monitor(7, 7)
    with pytest.raises(ValueError):
        store.set_workspace_tile(7, "diagonal")


def test_workspace_placement_clear_removes_entry(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.set_workspace_monitor(4, 2)
    store.set_workspace_tile(4, "right")

    store.clear_workspace_placement(4)

    placement = store.read_workspace_placement(4)
    assert placement.monitor is None
    assert placement.tile is None


def test_v21_document_migrates_to_workspace_placements(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(
        '{"version": 21, "current_notes": [], "in_progress_notes": [], '
        '"scheduled_notes": [], "blocked_notes": [], "used_notes": [], '
        '"done_notes": [], "projects": [], "tags": [], "groups": [], '
        '"browse_filters": {"projects": [], "groups": [], "tags": [], '
        '"harness": [], "model": [], "effort": []}, "workspace_filters": {}, '
        '"agent_presets": []}\n',
        encoding="utf-8",
    )

    store = NotesStore(path)
    document = store._read_document()

    assert document["version"] == SCHEMA_VERSION
    assert document["workspace_placements"] == {}