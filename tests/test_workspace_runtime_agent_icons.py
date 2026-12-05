"""Tests that workspace terminals launch with the agent's window class."""

from __future__ import annotations

import pytest

from src.notes import workspace_runtime


def _which(name: str) -> str | None:
    """Pretend only kitty is installed.

    Args:
        name: Executable name being looked up.

    Returns:
        A fake path for kitty, otherwise ``None``.
    """
    return "/usr/bin/kitty" if name == "kitty" else None


def test_agent_command_gets_provider_wm_class(monkeypatch):
    """A provider launcher passes ``--class`` with the installed icon class."""
    monkeypatch.setattr(workspace_runtime, "agent_key_for_argv", lambda argv: "cca")
    monkeypatch.setattr(
        workspace_runtime, "ensure_agent_window_icon", lambda key: f"kitty-agent-{key}"
    )

    commands = workspace_runtime._terminal_commands(["cca"], "/tmp", which=_which)

    assert commands[0] == [
        "/usr/bin/kitty",
        "--hold",
        "--class",
        "kitty-agent-cca",
        "--directory",
        "/tmp",
        "cca",
    ]


@pytest.mark.parametrize("wm_class", [None, ""])
def test_non_agent_command_keeps_default_class(monkeypatch, wm_class):
    """Plain shells and failed icon installs keep kitty's stock class."""
    monkeypatch.setattr(workspace_runtime, "agent_key_for_argv", lambda argv: None)
    monkeypatch.setattr(workspace_runtime, "ensure_agent_window_icon", lambda key: wm_class)

    commands = workspace_runtime._terminal_commands(["bash"], "/tmp", which=_which)

    assert commands[0] == ["/usr/bin/kitty", "--hold", "--directory", "/tmp", "bash"]
    assert "--class" not in commands[0]
