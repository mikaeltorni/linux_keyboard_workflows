"""Tests for expanding § sequence variables inside command-overlay commands.

Typing ``§cat ls`` into the colored §ki/§km overlay must expand ``§cat`` to
that binding's payload (``cd <path>``) and insert a shell separator before the
following command reaches the kitty launcher. The trigger prefix is configurable
via ``command_variable_prefix``.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.command_variable_expander import CommandVariableExpander  # noqa: E402
from src.hotkey_binding import HotkeyBinding  # noqa: E402


def _bindings():
    return [
        HotkeyBinding(
            sequence="cat",
            action="change_directory",
            description="Open automatic window tiling project",
            path="/home/mk/projects/linux_automatic_window_tiling",
        ),
        HotkeyBinding(
            sequence="par",
            action="type_command",
            description="Restart Phrase Automation service",
            command="systemctl --user restart phrase-automation-tmux.service",
        ),
        HotkeyBinding(
            sequence="tn",
            action="transform_clipboard_name",
            description="Transform clipboard name",
        ),
    ]


def _expander(prefix="§"):
    return CommandVariableExpander(bindings=_bindings(), prefix=prefix)


def test_change_directory_sequence_expands_to_cd_command():
    expander = _expander()
    result = expander.expand("§cat && ls")
    assert result == "cd /home/mk/projects/linux_automatic_window_tiling && ls"


def test_change_directory_sequence_inserts_separator_before_following_command():
    expander = _expander()
    result = expander.expand("§cat ls -la")
    assert result == "cd /home/mk/projects/linux_automatic_window_tiling && ls -la"


def test_change_directory_sequence_without_following_command_gets_no_separator():
    expander = _expander()
    assert expander.expand("§cat") == "cd /home/mk/projects/linux_automatic_window_tiling"


def test_type_command_sequence_expands_to_its_command():
    expander = _expander()
    assert expander.expand("§par") == "systemctl --user restart phrase-automation-tmux.service"


def test_type_command_sequence_keeps_following_text_as_arguments():
    expander = _expander()
    assert expander.expand("§par --recent") == "systemctl --user restart phrase-automation-tmux.service --recent"


def test_multiple_variables_expand_in_one_command():
    expander = _expander()
    result = expander.expand("§cat && §par")
    assert result == (
        "cd /home/mk/projects/linux_automatic_window_tiling && systemctl --user restart phrase-automation-tmux.service"
    )


def test_change_directory_sequence_inserts_separator_before_command_variable():
    expander = _expander()
    result = expander.expand("§cat §par")
    assert result == (
        "cd /home/mk/projects/linux_automatic_window_tiling && systemctl --user restart phrase-automation-tmux.service"
    )


def test_unknown_sequence_is_left_verbatim():
    expander = _expander()
    assert expander.expand("§nope && ls") == "§nope && ls"


def test_unexpandable_action_is_left_verbatim():
    """Bindings without a command payload (e.g. clipboard transforms) stay as typed."""
    expander = _expander()
    assert expander.expand("§tn") == "§tn"


def test_command_without_variables_is_unchanged():
    expander = _expander()
    assert expander.expand("ls -la") == "ls -la"


def test_custom_prefix_is_honored():
    expander = _expander(prefix="$")
    assert expander.expand("$par && ls") == "systemctl --user restart phrase-automation-tmux.service && ls"
    # The default § prefix must not trigger when a custom prefix is set.
    assert expander.expand("§par") == "§par"


def test_none_and_empty_commands_pass_through():
    expander = _expander()
    assert expander.expand(None) is None
    assert expander.expand("") == ""


def test_variable_must_match_whole_token():
    """§catx must not partially match the cat binding."""
    expander = _expander()
    assert expander.expand("§catx") == "§catx"
