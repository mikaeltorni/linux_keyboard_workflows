"""Tests for launching commands entered through the command overlay."""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, mock_open, patch

from src.hotkey_binding import HotkeyBinding


def _binding(**overrides) -> HotkeyBinding:
    values = {
        "sequence": "ki",
        "action": "command_overlay",
        "description": "Kitty launcher",
        "script": "dist/kitty-single-launcher",
    }
    values.update(overrides)
    return HotkeyBinding(**values)


def test_launch_resolves_relative_script_and_detaches_process(tmp_path):
    from src.command_overlay_launcher import CommandOverlayLauncher

    launcher = CommandOverlayLauncher(project_root=tmp_path)
    binding = _binding()
    log_file = mock_open()
    log_handle = log_file.return_value

    with (
        patch("builtins.open", log_file),
        patch("src.command_overlay_launcher.subprocess.Popen") as popen,
    ):
        launcher.launch(binding, "pytest -q")

    expected_script = tmp_path / binding.script
    popen.assert_called_once_with(
        [str(expected_script), "--command", "pytest -q"],
        cwd=str(tmp_path),
        stdout=log_handle,
        stderr=log_handle,
        stdin=-3,
        start_new_session=True,
        env=os.environ.copy(),
    )
    log_file.assert_called_once_with(tmp_path / ".log" / "command_overlay.log", "ab")


def test_launch_preserves_absolute_script_and_forwards_base_dir(tmp_path):
    from src.command_overlay_launcher import CommandOverlayLauncher

    script = tmp_path / "launcher.py"
    launcher = CommandOverlayLauncher(project_root=tmp_path)
    binding = _binding(script=str(script), base_dir="/work/projects")

    with (
        patch("builtins.open", mock_open()),
        patch("src.command_overlay_launcher.subprocess.Popen") as popen,
    ):
        launcher.launch(binding, "codex")

    assert popen.call_args.args[0] == [
        sys.executable,
        str(script),
        "--command",
        "codex",
        "--cwd",
        "/work/projects",
    ]


def test_launch_forwards_user_configured_clean_git_commands(tmp_path):
    """The launcher must use binding data instead of hardcoded command names."""
    from src.command_overlay_launcher import CommandOverlayLauncher

    launcher = CommandOverlayLauncher(project_root=tmp_path)
    binding = _binding(
        skip_clean_git_for_commands=("custom-commit", "other-commit")
    )

    with (
        patch("builtins.open", mock_open()),
        patch("src.command_overlay_launcher.subprocess.Popen") as popen,
    ):
        launcher.launch(binding, "custom-commit")

    assert popen.call_args.args[0][-4:] == [
        "--skip-clean-git-command",
        "custom-commit",
        "--skip-clean-git-command",
        "other-commit",
    ]


def test_launch_skips_missing_script(capsys, tmp_path):
    from src.command_overlay_launcher import CommandOverlayLauncher

    launcher = CommandOverlayLauncher(project_root=tmp_path)
    launcher.launch(_binding(script=None), "pytest")

    assert "Missing script" in capsys.readouterr().out


def test_launch_skips_empty_command(capsys, tmp_path):
    from src.command_overlay_launcher import CommandOverlayLauncher

    launcher = CommandOverlayLauncher(project_root=tmp_path)
    launcher.launch(_binding(), None)

    assert "No command typed" in capsys.readouterr().out


def test_launch_reports_process_errors(capsys, tmp_path):
    from src.command_overlay_launcher import CommandOverlayLauncher

    launcher = CommandOverlayLauncher(project_root=tmp_path)

    with (
        patch("builtins.open", mock_open()),
        patch(
            "src.command_overlay_launcher.subprocess.Popen",
            side_effect=OSError("spawn failed"),
        ),
    ):
        launcher.launch(_binding(), "pytest")

    assert "spawn failed" in capsys.readouterr().out


def test_executor_delegates_command_overlay_to_injected_launcher():
    from src.hotkey.action_executor import HotkeyActionExecutor

    launcher = MagicMock()
    executor = HotkeyActionExecutor(
        emitter=MagicMock(),
        clipboard_manager=MagicMock(),
        name_transformer=MagicMock(),
        command_overlay_launcher=launcher,
    )
    binding = _binding()

    executor.execute(binding, MagicMock(), command_text="pytest")

    launcher.launch.assert_called_once_with(binding, "pytest")


def test_launch_accepts_the_retired_python_launcher_name(tmp_path):
    """Keep custom bindings that name a replaced launcher script working.

    Parameters: tmp_path - isolated project root.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.command_overlay_launcher import CommandOverlayLauncher

    launcher = CommandOverlayLauncher(project_root=tmp_path)
    with patch("src.command_overlay_launcher.subprocess.Popen") as popen:
        launcher.launch(_binding(script="scripts/kitty_multi_launcher.py"), "ls")
    expected = [str(tmp_path / "dist/kitty-multi-launcher"), "--command", "ls"]
    assert popen.call_args.args[0] == expected
    print("None")
