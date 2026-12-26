"""Regression: workspace-ready blink/bass cue must stay fully removed.

The workspace-pitched ready cue (and its phase-flap / no-chatter follow-ups)
was reverted from master. These tests drive the shipped modules so a re-
introduction of WorkspaceReadySounds wiring fails the suite.
"""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.agent_monitor.runner import AgentMonitorRunner
from tests.agent_monitor_harness import make_runner
from src.interceptor_builder import HotkeyInterceptorBuilder
from src.sound_player import SoundPlayer


def test_workspace_ready_sounds_module_is_absent() -> None:
    """The dedicated cue module must not be importable from the shipped tree."""
    module_path = (
        Path(__file__).resolve().parents[1] / "src" / "notes" / "workspace_ready_sounds.py"
    )
    assert not module_path.exists(), f"cue module still on disk: {module_path}"
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("src.notes.workspace_ready_sounds")


def test_agent_monitor_runner_has_no_status_listener_or_workspace_provider() -> None:
    """AgentMonitorRunner must not accept cue-only kwargs after the reverts.

    ``on_statuses``, ``note_workspace_provider``, and
    ``note_workspaces_provider`` existed only to pitch workspace-ready sounds.
    """
    params = inspect.signature(AgentMonitorRunner.__init__).parameters
    for banned in (
        "on_statuses",
        "note_workspace_provider",
        "note_workspaces_provider",
    ):
        assert banned not in params, f"AgentMonitorRunner still accepts {banned}"

    runner = make_runner()
    assert not hasattr(runner, "_on_statuses")
    assert not hasattr(runner, "_note_workspace_provider")
    assert not hasattr(runner, "_note_workspaces_provider")


def test_interceptor_builder_does_not_build_workspace_ready_sounds() -> None:
    """HotkeyInterceptorBuilder must not construct or wire the ready cue."""
    builder = HotkeyInterceptorBuilder()
    assert not hasattr(builder, "_build_workspace_ready_sounds")

    source = Path(inspect.getsourcefile(HotkeyInterceptorBuilder) or "").read_text(
        encoding="utf-8"
    )
    assert "WorkspaceReadySounds" not in source
    assert "workspace_ready_sounds" not in source
    assert "on_statuses" not in source
    assert "note_workspace_provider" not in source


def test_build_agent_monitor_runner_omits_cue_wiring() -> None:
    """``_build_agent_monitor_runner`` must not pass cue kwargs to the runner."""
    builder = HotkeyInterceptorBuilder()
    sequence_tracker = MagicMock()
    notes_store = MagicMock()
    notes_in_progress_store = MagicMock()
    notes_in_progress_store.list_notes.return_value = []

    monitor = builder._build_agent_monitor_runner(
        sequence_tracker=sequence_tracker,
        notes_store=notes_store,
        notes_in_progress_store=notes_in_progress_store,
    )
    assert isinstance(monitor, AgentMonitorRunner)
    assert not hasattr(monitor, "_on_statuses")
    assert not hasattr(monitor, "_note_workspace_provider")
    sequence_tracker.set_agent_status_provider.assert_called_once()
    sequence_tracker.set_agent_title_provider.assert_called_once()


def test_notes_store_has_no_get_project_workspace() -> None:
    """``get_project_workspace`` existed only to pitch the ready cue."""
    from src.notes.notes_store import NotesStore

    assert not hasattr(NotesStore, "get_project_workspace")


def test_sound_player_and_default_binding_sounds_still_exist() -> None:
    """Unrelated binding/default sound playback must remain available."""
    player = SoundPlayer(enabled=False, logger=MagicMock())
    assert hasattr(player, "play")
    source = Path(inspect.getsourcefile(HotkeyInterceptorBuilder) or "").read_text(
        encoding="utf-8"
    )
    assert "SoundPlayer" in source
    assert "_build_sound_player" in source
    assert "default_sound" in source
