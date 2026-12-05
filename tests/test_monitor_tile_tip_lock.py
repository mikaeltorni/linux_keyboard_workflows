"""Tip-lock: fail pytest when the branch checks out the wrong implementation."""

from __future__ import annotations

import inspect
from pathlib import Path

from src.notes import notes_store, workspace_runtime
from src.notes.notes_store import SCHEMA_VERSION, NotesStore


def test_workspace_monitor_placement_module_is_present():
    assert Path("src/notes/workspace_monitor_placement.py").is_file()


def test_super_t_bridge_and_anti_plan_tests_are_absent():
    assert not Path("src/notes/auto_tile_bridge.py").is_file()
    assert not Path("tests/test_monitor_tile_plan_contract.py").is_file()


def test_notes_store_uses_workspace_placements_schema_v22():
    assert SCHEMA_VERSION == 23
    assert hasattr(NotesStore, "read_workspace_placement")
    assert hasattr(NotesStore, "set_workspace_monitor")
    assert hasattr(NotesStore, "set_workspace_tile")
    assert not hasattr(NotesStore, "set_project_monitor")
    assert not hasattr(NotesStore, "set_project_auto_tile")
    source = Path("src/notes/notes_store.py").read_text(encoding="utf-8")
    assert "workspace_placements" in source


def test_workspace_runtime_does_not_import_super_t_trigger():
    runtime_source = Path("src/notes/workspace_runtime.py").read_text(encoding="utf-8")
    assert "auto_tile_bridge" not in runtime_source
    assert "trigger_auto_tile" not in runtime_source
    assert "apply_workspace_monitor_placement" in runtime_source
    assert "workspace_monitor_placement" in inspect.getsource(workspace_runtime)
    assert "workspace_monitor_placement" in inspect.getsource(notes_store)