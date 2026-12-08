"""Regression coverage for directory commands typed by hotkey shortcuts."""

from unittest.mock import Mock

import pytest

from src.hotkey.action_executor import HotkeyActionExecutor
from src.hotkey_binding import HotkeyBinding


@pytest.mark.parametrize(
    ("path", "command"),
    [
        ("~/projects/linux_agent_command_center", "cd /tmp/pa-test-home/projects/linux_agent_command_center"),
        ("~", "cd /tmp/pa-test-home"),
        ("~/my projects", "cd '/tmp/pa-test-home/my projects'"),
        ("/srv/repos", "cd /srv/repos"),
        ("projects", "cd projects"),
    ],
)
def test_directory_shortcut_types_shell_path(monkeypatch, path, command):
    """Type a usable directory command without depending on a tilde keystroke.

    Parameters: monkeypatch - environment fixture; path - configured operand; command - expected typed text.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}, path={path}, command={command}")
    monkeypatch.setenv("HOME", "/tmp/pa-test-home")
    emitter = Mock()
    executor = HotkeyActionExecutor(emitter, Mock(), Mock())
    binding = HotkeyBinding(sequence="cac", action="change_directory", description="Project", path=path)
    ui = Mock()

    executor.execute(binding, ui)

    emitter.type_text.assert_called_once_with(
        ui, command, append_enter=False, key_delay_seconds=0.004, initial_delay_seconds=0.02
    )
    print(None)
