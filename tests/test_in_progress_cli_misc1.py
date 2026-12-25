"""Tests for test_in_progress_cli: misc1 scenarios (moved from tests/test_in_progress_cli.py)."""
from __future__ import annotations

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401



def test_jump_sequence_from_identifier_strips_to_alnum():
    """§ sequences come from the typed identifier, lowercased alphanumeric."""
    assert in_progress_cli._jump_sequence_from_identifier("Kwad") == "kwad"
    assert in_progress_cli._jump_sequence_from_identifier("  my-app ") == "myapp"
    assert in_progress_cli._jump_sequence_from_identifier("§kwad") == "kwad"




def test_keyboard_passthrough_flag_roundtrip(tmp_path, monkeypatch):
    """Pass-through flag create/remove is visible to the interceptor probe."""
    flag = tmp_path / "keyboard_passthrough"
    monkeypatch.setattr(
        "src.keyboard_passthrough._PASSTHROUGH_FLAG",
        flag,
    )
    from src import keyboard_passthrough as kp

    assert not kp.keyboard_passthrough_enabled()
    kp.enable_keyboard_passthrough()
    assert kp.keyboard_passthrough_enabled()
    assert flag.is_file()
    kp.disable_keyboard_passthrough()
    assert not kp.keyboard_passthrough_enabled()




def test_soft_reload_does_not_respawn_the_interceptor(monkeypatch):
    """Jump-binding reload must not tmux-respawn the live interceptor.

    Each respawn destroys/recreates uinput and starts the NVIDIA DFP loop.
    """
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(in_progress_cli.subprocess, "run", fake_run)
    logger = _ReloadLogger()

    in_progress_cli._soft_reload_app_bindings(logger)

    assert calls == []
    assert logger.events[0][1] == "in_progress_cli.py:soft_reload_app_skipped"
