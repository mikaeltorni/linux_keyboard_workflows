"""Boundary differentials for command-variable payload and separator rules."""

import pytest

from src.command_variable_expander import CommandVariableExpander
from src.hotkey_binding import HotkeyBinding
from tests.test_command_variable_expander import _expander

CD_PAYLOAD = "cd /home/mk/projects/linux_automatic_window_tiling"
TYPE_PAYLOAD = "systemctl --user restart phrase-automation-tmux.service"


@pytest.mark.parametrize(
    "command",
    ["§cat&&ls", "§cat||ls", "§cat;ls", "§cat|ls", "§cat&ls", "§cat\nls", "§cat \t"],
)
def test_existing_separators_and_trailing_whitespace_are_preserved(command):
    """Avoid inserting another separator when the original already has one.
    Parameters: command - public command with an existing separator or trailing whitespace.
    Returns: None.
    """
    print(f"command={command!r}")
    result = _expander().expand(command)
    assert result == CD_PAYLOAD + command.removeprefix("§cat")
    print(None)


def test_tabs_before_a_command_keep_the_original_whitespace():
    """Insert the separator without consuming whitespace before the next command.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert _expander().expand("§cat\tls") == CD_PAYLOAD + " &&\tls"
    print(None)


def test_sequence_matching_is_case_insensitive():
    """Expand an uppercase variable through the lower-cased payload map.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert _expander().expand("§CAT ls") == CD_PAYLOAD + " && ls"
    print(None)


def test_empty_prefix_uses_the_default_prefix():
    """Treat an empty configured prefix as the default section sign.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert _expander(prefix="").expand("§par") == TYPE_PAYLOAD
    print(None)


@pytest.mark.parametrize(
    "binding",
    [
        HotkeyBinding(sequence="x", action="change_directory", description="missing path"),
        HotkeyBinding(sequence="x", action="type_command", description="missing command"),
        HotkeyBinding(
            sequence="x", action="transform_clipboard_name", description="wrong action", command="hidden"
        ),
    ],
)
def test_bindings_without_an_expandable_payload_remain_verbatim(binding):
    """Leave variables unchanged when their binding has no textual payload.
    Parameters: binding - configured binding without an eligible action and payload.
    Returns: None.
    """
    print(f"binding={binding!r}")
    expander = CommandVariableExpander(bindings=[binding])
    assert expander.expand("§x ls") == "§x ls"
    print(None)


def test_last_duplicate_sequence_wins():
    """Keep the last payload assigned to a duplicate lower-cased sequence.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    bindings = [
        HotkeyBinding(sequence="dup", action="type_command", description="first", command="first"),
        HotkeyBinding(sequence="dup", action="type_command", description="second", command="second"),
    ]
    assert CommandVariableExpander(bindings=bindings).expand("§dup") == "second"
    print(None)


def test_regex_prefix_is_literal_not_a_wildcard():
    """Treat regex punctuation in a custom prefix as literal text.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    expander = _expander(prefix=".")
    assert expander.expand(".par") == TYPE_PAYLOAD
    assert expander.expand("xpar") == "xpar"
    print(None)


def test_no_bindings_leave_variables_verbatim():
    """Accept an omitted binding list without inventing expansions.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert CommandVariableExpander().expand("§cat") == "§cat"
    print(None)


@pytest.mark.parametrize(
    ("sequence", "token", "expected"),
    [
        ("k", "§K", "payload"),
        ("s", "§ſ", "§ſ"),
        ("ſ", "§ſ", "payload"),
        ("i", "§İ", "§İ"),
        ("i\u0307", "§İ", "payload"),
        ("İ", "§İ", "payload"),
        ("i", "§ı", "§ı"),
        ("ı", "§ı", "payload"),
        ("aı", "§Aı", "payload"),
        ("ä", "§ä", "§ä"),
    ],
)
def test_unicode_case_folding_matches_original(sequence, token, expected):
    """Preserve Unicode regex matching and lower-cased payload lookup.
    Parameters: sequence - configured sequence; token - public variable; expected - original result.
    Returns: None.
    """
    print(f"sequence={sequence!r} token={token!r} expected={expected!r}")
    binding = HotkeyBinding(
        sequence=sequence, action="type_command", description="unicode", command="payload"
    )
    assert CommandVariableExpander(bindings=[binding]).expand(token) == expected
    print(None)


@pytest.mark.parametrize(
    ("prefix", "command"),
    [
        ("i", "İpar"),
        ("i", "ıpar"),
        ("İ", "ipar"),
        ("ı", "Ipar"),
        ("s", "ſpar"),
        ("ſ", "Spar"),
        ("k", "Kpar"),
        ("K", "Kpar"),
        ("ä", "Äpar"),
    ],
)
def test_unicode_case_folding_applies_to_literal_prefix(prefix, command):
    """Apply the original IGNORECASE contract to literal prefix characters.
    Parameters: prefix - configured literal prefix; command - public variable command.
    Returns: None.
    """
    print(f"prefix={prefix!r} command={command!r}")
    assert _expander(prefix=prefix).expand(command) == TYPE_PAYLOAD
    print(None)
