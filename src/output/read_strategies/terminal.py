"""Terminal emulator clipboard read strategies (kitty)."""


def build_strategies(command_reader):  # noqa: ANN202, ANN001
    """Return clipboard read strategies for terminal emulators.

    Args:
        command_reader: Function that reads clipboard text by executing a command.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811
    from ..terminal_env import in_kitty_terminal

    # Off a kitty terminal the clipboard kitten blocks for seconds waiting on an
    # OSC-52 reply, so only offer it when kitty actually owns the clipboard.
    if not in_kitty_terminal():
        return []

    return [
        ClipboardReadStrategy(
            "kitty-clipboard",
            lambda: command_reader(["kitty", "+kitten", "clipboard", "--get-clipboard"]),
        ),
        ClipboardReadStrategy(
            "kitty-primary",
            lambda: command_reader(["kitty", "+kitten", "clipboard", "--get-primary"]),
        ),
    ]
