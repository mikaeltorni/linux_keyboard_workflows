"""Tests for src/hotkey/action_executor.py — HotkeyActionExecutor."""

from unittest.mock import MagicMock, patch

import pytest


class TestHotkeyActionExecutor:
    """Test suite for HotkeyActionExecutor."""

    def test_init_stores_dependencies(self):
        """__init__ should store all dependency references."""
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        assert executor.emitter is mock_emitter
        assert executor.clipboard_manager is mock_clipboard_manager
        assert executor.name_transformer is mock_name_transformer

    def test_init_stores_bindings_when_provided(self):
        """__init__ should store bindings list when provided for list_commands."""
        from src.hotkey.action_executor import HotkeyActionExecutor
        from src.hotkey_binding import HotkeyBinding

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        binding1 = HotkeyBinding(
            sequence="cac", action="change_directory",
            description="Agent Command Center", path="/home/mk/projects/agent_command_center"
        )
        binding2 = HotkeyBinding(
            sequence="tn", action="transform_clipboard_name",
            description="Transform clipboard name"
        )

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
            bindings=[binding1, binding2],
        )

        assert executor.bindings == [binding1, binding2]

    def test_execute_devbuild_status_delegates_without_typing(self):
        """The §d action queues the notifier and leaves the focused app untouched."""
        from src.hotkey.action_executor import HotkeyActionExecutor
        from src.hotkey_binding import HotkeyBinding

        notifier = MagicMock()
        emitter = MagicMock()
        executor = HotkeyActionExecutor(
            emitter=emitter,
            clipboard_manager=MagicMock(),
            name_transformer=MagicMock(),
            devbuild_status_notifier=notifier,
        )

        executor.execute(
            HotkeyBinding(sequence="d", action="devbuild_status", description="Loaded build"),
            MagicMock(),
        )

        notifier.show.assert_called_once_with()
        emitter.type_text.assert_not_called()

    def test_execute_change_directory_uses_drop_safe_key_delay(self):
        """Directory output must retain every character at terminal startup."""
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§w", action="change_directory", path="/home/mk/projects")
        mock_ui = MagicMock()

        executor.execute(mock_binding, mock_ui)

        mock_emitter.type_text.assert_called_once_with(
            mock_ui,
            "cd /home/mk/projects",
            append_enter=False,
            key_delay_seconds=0.004,
            initial_delay_seconds=0.02,
        )

    def test_execute_change_directory_skips_when_no_path(self):
        """Skip directory output when the binding has no path.

        Parameters: self - test case receiver.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§w", action="change_directory", path=None)
        mock_ui = MagicMock()

        with patch("builtins.print") as mock_print:
            executor.execute(mock_binding, mock_ui)

        assert not mock_emitter.type_text.called
        assert any("Missing path" in str(call) for call in mock_print.call_args_list)
        print(None)

    def test_execute_type_command_types_and_opens_enter(self):
        """execute() with type_command should type the command and optionally press Enter."""
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(
            sequence="§par",
            action="type_command",
            command="systemctl --user restart phrase-automation-tmux.service",
            append_enter=True,
        )
        mock_ui = MagicMock()

        executor.execute(mock_binding, mock_ui)

        mock_emitter.type_text.assert_called_once_with(
            mock_ui, "systemctl --user restart phrase-automation-tmux.service", append_enter=True
        )

    def test_execute_launch_command_starts_process_without_typing_or_printing(self):
        """launch_command should consume the shortcut and leave focused text untouched."""
        from src.hotkey.action_executor import HotkeyActionExecutor
        from src.hotkey_binding import HotkeyBinding

        mock_emitter = MagicMock()
        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=MagicMock(),
            name_transformer=MagicMock(),
        )
        binding = HotkeyBinding(
            sequence="1",
            action="launch_command",
            description="Run a background command",
            command="printf background",
        )

        with patch("src.hotkey.action_executor.subprocess.Popen") as popen, \
                patch("builtins.print") as mock_print:
            executor.execute(binding, MagicMock())

        mock_emitter.type_text.assert_not_called()
        mock_emitter.emit_chord.assert_not_called()
        mock_print.assert_not_called()
        argv = popen.call_args[0][0]
        assert argv == ["bash", "-lc", "printf background"]
        assert popen.call_args.kwargs["start_new_session"] is True

    def test_execute_paste_command_types_note_with_fast_delay(self):
        """execute() with paste_command should type notes directly and quickly."""
        from src.hotkey.action_executor import (
            HotkeyActionExecutor,
            NOTE_TYPE_KEY_DELAY_SECONDS,
        )

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=MagicMock(),
        )

        mock_binding = MagicMock(
            sequence="",
            action="paste_command",
            command="a big\nmulti-line note",
            append_enter=False,
        )
        mock_ui = MagicMock()

        executor.execute(mock_binding, mock_ui)

        mock_clipboard_manager.read_text.assert_not_called()
        mock_clipboard_manager.write_text.assert_not_called()
        mock_emitter.type_text.assert_called_once_with(
            mock_ui,
            "a big\nmulti-line note",
            append_enter=False,
            key_delay_seconds=NOTE_TYPE_KEY_DELAY_SECONDS,
        )
        assert not mock_emitter.emit_chord.called

    def test_execute_paste_command_skips_when_no_command(self):
        """Skip note output when command text is missing.

        Parameters: self - test case receiver.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=MagicMock(),
        )

        mock_binding = MagicMock(
            sequence="", action="paste_command", command=None, description="Empty note"
        )
        mock_ui = MagicMock()

        with patch("builtins.print") as mock_print:
            executor.execute(mock_binding, mock_ui)

        assert not mock_emitter.type_text.called
        assert not mock_emitter.emit_chord.called
        assert any("Missing command" in str(call) for call in mock_print.call_args_list)
        print(None)

    def test_execute_type_command_skips_when_no_command(self):
        """Skip command output when command text is missing.

        Parameters: self - test case receiver.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§x", action="type_command", command=None)
        mock_ui = MagicMock()

        with patch("builtins.print") as mock_print:
            executor.execute(mock_binding, mock_ui)

        assert not mock_emitter.type_text.called
        assert any("Missing command" in str(call) for call in mock_print.call_args_list)
        print(None)

    def test_execute_transform_clipboard_name_types_transformed_text(self):
        """execute() with transform_clipboard_name should transform and type clipboard text."""
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        # Setup: read returns text, transformer transforms it, write succeeds
        mock_clipboard_manager.read_text.return_value = "Some Text Here"
        mock_name_transformer.transform.return_value = "SOME_TEXT_HERE"
        mock_clipboard_manager.write_text.return_value = True

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§tn", action="transform_clipboard_name")
        mock_ui = MagicMock()

        executor.execute(mock_binding, mock_ui)

        mock_clipboard_manager.read_text.assert_called_once()
        mock_name_transformer.transform.assert_called_once_with("Some Text Here")
        mock_clipboard_manager.write_text.assert_called_once_with("SOME_TEXT_HERE")
        mock_emitter.type_text.assert_called_once_with(
            mock_ui, "SOME_TEXT_HERE", append_enter=False
        )

    def test_execute_transform_clipboard_name_handles_empty_clipboard(self):
        """Handle an empty clipboard without emitting transformed text.

        Parameters: self - test case receiver.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        mock_clipboard_manager.read_text.return_value = None

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§tn", action="transform_clipboard_name")
        mock_ui = MagicMock()

        with patch("builtins.print") as mock_print:
            executor.execute(mock_binding, mock_ui)

        assert not mock_emitter.type_text.called
        assert any(
            "empty or unavailable" in str(call).lower()
            for call in mock_print.call_args_list
        )
        print(None)

    def test_execute_transform_clipboard_name_handles_no_tokens(self):
        """Handle clipboard text without alphanumeric tokens.

        Parameters: self - test case receiver.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        mock_clipboard_manager.read_text.return_value = "   "  # whitespace only
        mock_name_transformer.transform.return_value = ""

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§tn", action="transform_clipboard_name")
        mock_ui = MagicMock()

        with patch("builtins.print") as mock_print:
            executor.execute(mock_binding, mock_ui)

        assert not mock_emitter.type_text.called
        assert any(
            "alphanumeric tokens" in str(call)
            for call in mock_print.call_args_list
        )
        print(None)

    def test_execute_unsupported_action_skips_with_message(self):
        """Skip unsupported actions and report why.

        Parameters: self - test case receiver.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§x", action="unknown_action")
        mock_ui = MagicMock()

        with patch("builtins.print") as mock_print:
            executor.execute(mock_binding, mock_ui)

        assert not mock_emitter.type_text.called
        assert any(
            "Unsupported action" in str(call)
            for call in mock_print.call_args_list
        )
        print(None)


class TestHotkeyActionExecutorListCommands:
    """Test suite for the list_commands action type."""

    def test_execute_list_commands_prints_formatted_binding_list(self, capsys):
        """Print all configured bindings as a formatted list.

        Parameters: self - test case receiver; capsys - captured test output.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} capsys={capsys}")
        from src.hotkey.action_executor import HotkeyActionExecutor
        from src.hotkey_binding import HotkeyBinding

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        binding1 = HotkeyBinding(
            sequence="cac", action="change_directory",
            description="Agent Command Center", path="/home/mk/projects/agent_command_center"
        )
        binding2 = HotkeyBinding(
            sequence="tn", action="transform_clipboard_name",
            description="Transform clipboard name"
        )
        binding3 = HotkeyBinding(
            sequence="par", action="type_command",
            description="Restart Phrase Automation service",
            command="systemctl --user restart phrase-automation-tmux.service", append_enter=True
        )

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
            bindings=[binding1, binding2, binding3],
        )

        mock_binding = MagicMock(sequence="§pls", action="list_commands")
        mock_ui = MagicMock()

        executor.execute(mock_binding, mock_ui)

        captured = capsys.readouterr()
        assert "Available Phrase Automation Commands" in captured.out
        assert "cac - Agent Command Center" in captured.out
        assert "tn - Transform clipboard name" in captured.out
        assert "par - Restart Phrase Automation service" in captured.out
        output_lines = captured.out.splitlines()
        header_index = output_lines.index("Available Phrase Automation Commands")
        data_lines = [
            line
            for line in output_lines[header_index + 2:]
            if line and not line.startswith("===")
        ]
        assert data_lines == [
            "cac - Agent Command Center",
            "par - Restart Phrase Automation service",
            "tn - Transform clipboard name",
        ]
        assert not mock_emitter.type_text.called
        print(None)

    def test_execute_list_commands_handles_empty_bindings(self, capsys):
        """execute() with list_commands should handle empty bindings gracefully."""
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
            bindings=[],
        )

        mock_binding = MagicMock(sequence="§pls", action="list_commands")
        mock_ui = MagicMock()

        executor.execute(mock_binding, mock_ui)

        captured = capsys.readouterr()
        assert "Available Phrase Automation Commands" in captured.out
        assert "(no commands configured)" in captured.out
        assert not mock_emitter.type_text.called

    def test_execute_list_commands_skips_when_no_bindings(self, capsys):
        """execute() with list_commands should skip when bindings are not provided."""
        from src.hotkey.action_executor import HotkeyActionExecutor

        mock_emitter = MagicMock()
        mock_clipboard_manager = MagicMock()
        mock_name_transformer = MagicMock()

        # No bindings passed to constructor
        executor = HotkeyActionExecutor(
            emitter=mock_emitter,
            clipboard_manager=mock_clipboard_manager,
            name_transformer=mock_name_transformer,
        )

        mock_binding = MagicMock(sequence="§pls", action="list_commands")
        mock_ui = MagicMock()

        executor.execute(mock_binding, mock_ui)

        captured = capsys.readouterr()
        assert "No bindings available" in captured.out
        assert not mock_emitter.type_text.called


def test_cac_path_application_does_not_play_completion_sound(tmp_path, monkeypatch):
    """Apply the configured `cac` path without playing a completion sound.

    Parameters: tmp_path - isolated home directory; monkeypatch - environment fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    from src.hotkey.action_executor import HotkeyActionExecutor
    from src.hotkey.config_loader import HotkeyConfigLoader

    monkeypatch.setenv("HOME", str(tmp_path))
    projects_root = tmp_path / "projects"
    target = projects_root / "linux_agent_command_center"
    target.mkdir(parents=True)
    config = HotkeyConfigLoader(projects_root=projects_root).load()
    binding = next(item for item in config.bindings if item.sequence == "cac")
    sound_player = MagicMock()
    emitter = MagicMock()
    ui = MagicMock()
    executor = HotkeyActionExecutor(
        emitter=emitter,
        clipboard_manager=MagicMock(),
        name_transformer=MagicMock(),
        sound_player=sound_player,
        default_sound=config.default_sound,
    )

    executor.execute(binding, ui)

    emitter.type_text.assert_called_once_with(
        ui,
        f"cd {target}",
        append_enter=False,
        key_delay_seconds=0.004,
        initial_delay_seconds=0.02,
    )
    sound_player.play.assert_not_called()
    print(None)
