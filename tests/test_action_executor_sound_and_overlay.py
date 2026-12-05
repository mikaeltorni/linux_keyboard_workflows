"""Tests for action-executor sound playback and command_overlay execution."""

import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.action_executor import HotkeyActionExecutor  # noqa: E402
from src.hotkey_binding import HotkeyBinding  # noqa: E402


def _executor(sound_player=None, default_sound=None):
    return HotkeyActionExecutor(
        emitter=MagicMock(),
        clipboard_manager=MagicMock(),
        name_transformer=MagicMock(),
        sound_player=sound_player,
        default_sound=default_sound,
    )


def test_execute_plays_binding_specific_sound():
    sound_player = MagicMock()
    executor = _executor(sound_player=sound_player, default_sound="sounds/command.mp3")
    binding = HotkeyBinding(sequence="x", action="type_command", description="", command="ls", sound="sounds/custom.mp3")
    executor.execute(binding, MagicMock())
    sound_player.play.assert_called_once_with("sounds/custom.mp3")


def test_execute_falls_back_to_default_sound():
    sound_player = MagicMock()
    executor = _executor(sound_player=sound_player, default_sound="sounds/command.mp3")
    binding = HotkeyBinding(sequence="x", action="type_command", description="", command="ls")
    executor.execute(binding, MagicMock())
    sound_player.play.assert_called_once_with("sounds/command.mp3")


def test_execute_without_sound_player_is_safe():
    executor = _executor()
    binding = HotkeyBinding(sequence="x", action="type_command", description="", command="ls")
    executor.execute(binding, MagicMock())  # must not raise


def test_command_overlay_skips_immediate_sound():
    """command_overlay sounds play at overlay entry (router), not at execution."""
    sound_player = MagicMock()
    executor = _executor(sound_player=sound_player, default_sound="sounds/command.mp3")
    binding = HotkeyBinding(
        sequence="ki", action="command_overlay", description="",
        script="scripts/kitty_single_launcher.py", sound="sounds/kitten.mp3",
    )
    with patch("src.command_overlay_launcher.subprocess.Popen"):
        executor.execute(binding, MagicMock(), command_text="ls")
    sound_player.play.assert_not_called()


def test_command_overlay_launches_configured_script():
    executor = _executor()
    binding = HotkeyBinding(
        sequence="ki", action="command_overlay", description="",
        script="scripts/kitty_single_launcher.py",
    )
    with patch("src.command_overlay_launcher.subprocess.Popen") as popen:
        executor.execute(binding, MagicMock(), command_text="ls -la")
    argv = popen.call_args[0][0]
    assert argv[1].endswith("scripts/kitty_single_launcher.py")
    assert "--command" in argv
    assert argv[argv.index("--command") + 1] == "ls -la"


def test_command_overlay_without_command_text_is_skipped():
    executor = _executor()
    binding = HotkeyBinding(
        sequence="ki", action="command_overlay", description="",
        script="scripts/kitty_single_launcher.py",
    )
    with patch("src.command_overlay_launcher.subprocess.Popen") as popen:
        executor.execute(binding, MagicMock(), command_text=None)
    popen.assert_not_called()


def test_command_overlay_passes_base_dir_as_cwd():
    """A configured base_dir must reach the launcher script as --cwd."""
    executor = _executor()
    binding = HotkeyBinding(
        sequence="km", action="command_overlay", description="",
        script="scripts/kitty_multi_launcher.py", base_dir="/home/mk/projects",
    )
    with patch("src.command_overlay_launcher.subprocess.Popen") as popen:
        executor.execute(binding, MagicMock(), command_text="ls")
    argv = popen.call_args[0][0]
    assert argv[argv.index("--cwd") + 1] == "/home/mk/projects"


def test_command_overlay_without_base_dir_omits_cwd():
    """Without base_dir, the script keeps its own cwd resolution chain."""
    executor = _executor()
    binding = HotkeyBinding(
        sequence="ki", action="command_overlay", description="",
        script="scripts/kitty_single_launcher.py",
    )
    with patch("src.command_overlay_launcher.subprocess.Popen") as popen:
        executor.execute(binding, MagicMock(), command_text="ls")
    argv = popen.call_args[0][0]
    assert "--cwd" not in argv


def test_command_overlay_expands_section_variables_before_launch():
    """§ sequence variables must be expanded in the command handed to the launcher."""
    cd_binding = HotkeyBinding(
        sequence="cat", action="change_directory", description="",
        path="/home/mk/projects/linux_automatic_window_tiling",
    )
    executor = HotkeyActionExecutor(
        emitter=MagicMock(), clipboard_manager=MagicMock(), name_transformer=MagicMock(),
        bindings=[cd_binding],
    )
    binding = HotkeyBinding(
        sequence="ki", action="command_overlay", description="",
        script="scripts/kitty_single_launcher.py",
    )
    with patch("src.command_overlay_launcher.subprocess.Popen") as popen:
        executor.execute(binding, MagicMock(), command_text="§cat ls")
    argv = popen.call_args[0][0]
    command = argv[argv.index("--command") + 1]
    assert command == "cd /home/mk/projects/linux_automatic_window_tiling && ls"


def test_save_project_command_runs_cwd_lookup_in_a_background_thread():
    """Saving must not perform focused-window discovery on the hotkey thread."""
    store = MagicMock()
    executor = HotkeyActionExecutor(
        emitter=MagicMock(),
        clipboard_manager=MagicMock(),
        name_transformer=MagicMock(),
        saved_command_store=store,
        project_path_resolver=lambda: "/projects/web",
    )
    binding = HotkeyBinding(
        sequence="scp", action="save_project_command", description="Save project command"
    )

    class ImmediateThread:
        def __init__(self, *, target, args, **_kwargs):
            self.target = target
            self.args = args

        def start(self):
            self.target(*self.args)

    with patch("src.hotkey.action_executor.threading.Thread", ImmediateThread):
        executor.execute(binding, MagicMock(), command_text="npx run dev")

    store.save.assert_called_once_with(
        "npx run dev", scope="project", project_path="/projects/web"
    )
