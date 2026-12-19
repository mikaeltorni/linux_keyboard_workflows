"""Tests for test_notes_mode_components: agent scenarios (moved from tests/test_notes_mode_components.py)."""
from __future__ import annotations

from tests.test_notes_mode_components_support import *  # noqa: F401,F403
from tests.test_notes_mode_components_support import _assert_owned_by, _cases, _controller_methods  # noqa: F401



def test_agent_launch_methods_live_in_the_agent_launch_mixin() -> None:
    """Dispatch/launch flow methods are defined by ``notes_mode_agent_launch``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    agent_launch = importlib.import_module("src.hotkey.notes_mode_agent_launch")

    assert issubclass(
        notes_mode.NotesModeController, agent_launch.NotesAgentLaunchMixin
    )
    _assert_owned_by(
        "notes_mode_agent_launch",
        lambda name: "dispatch" in name or "launch" in name,
        exempt=AGENT_LAUNCH_EXEMPT_METHODS,
    )




def test_agent_config_methods_live_in_the_agent_config_mixin() -> None:
    """Model/effort selection methods are defined by ``notes_mode_agent_config``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    agent_config = importlib.import_module("src.hotkey.notes_mode_agent_config")

    assert issubclass(
        notes_mode.NotesModeController, agent_config.NotesAgentConfigMixin
    )
    _assert_owned_by(
        "notes_mode_agent_config",
        lambda name: "model" in name or "effort" in name,
        exempt=AGENT_CONFIG_EXEMPT_METHODS,
    )




def test_agent_monitor_methods_live_in_the_agent_monitor_mixin() -> None:
    """Provider/prefix/external-edit methods live in ``notes_mode_agent_monitor``.

    Guards the extraction twice over: every listed method must resolve to the
    mixin, and no new provider setter may reappear in the monolith.

    Parameters: none.
    Returns: None after verifying the monitor and its two feature overrides.
    """
    print("parameters=none")
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    monitor = importlib.import_module("src.hotkey.notes_mode_agent_monitor")
    binding = importlib.import_module("src.hotkey.notes_mode_acc_binding")
    summary = importlib.import_module("src.hotkey.notes_mode_summary")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, monitor.NotesAgentMonitorMixin)
    overrides = {
        "_agent_title_for_entry": summary,
        "drain_agent_monitor_refresh": binding,
    }
    assert overrides.keys() <= monitor.NotesAgentMonitorMixin.__dict__.keys()

    stragglers = [
        name
        for name in AGENT_MONITOR_METHODS
        if inspect.getmodule(getattr(controller, name)) is not overrides.get(name, monitor)
    ]
    assert not stragglers, f"agent-monitor methods left in notes_mode: {stragglers}"

    _assert_owned_by(
        "notes_mode_agent_monitor",
        lambda name: name.startswith("set_agent_") or "agent_monitor" in name,
    )
    print(None)
