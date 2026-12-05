"""Terminal emulator clipboard write strategies (kitty)."""


def build_strategies(text, command_writer):  # noqa: ANN202, ANN001, ANN002
    """Return clipboard write strategies for terminal emulators.

    Args:
        text: The text to write to the clipboard.
        command_writer: Function that writes text by executing a command.

    Returns:
        List of ClipboardWriteStrategy instances.
    """
    from . import ClipboardWriteStrategy  # noqa: F811
    from ..terminal_env import in_kitty_terminal

    # Off a kitty terminal the clipboard kitten blocks for seconds waiting on an
    # OSC-52 reply, so only offer it when kitty actually owns the clipboard.
    if not in_kitty_terminal():
        return []

    return [
        ClipboardWriteStrategy(
            "kitty-clipboard",
            lambda: command_writer(
                ["kitty", "+kitten", "clipboard", "--type", "clipboard"], text
            ),
        ),
        ClipboardWriteStrategy(
            "kitty-primary",
            lambda: command_writer(
                ["kitty", "+kitten", "clipboard", "--type", "primary"], text
            ),
        ),
    ]
