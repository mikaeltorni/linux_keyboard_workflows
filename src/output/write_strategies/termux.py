"""Termux Android clipboard write strategies."""


def build_strategies(text, command_writer):  # noqa: ANN202, ANN001, ANN002
    """Return clipboard write strategies for Termux environments.

    Args:
        text: The text to write to the clipboard.
        command_writer: Function that writes text by executing a command.

    Returns:
        List of ClipboardWriteStrategy instances.
    """
    from . import ClipboardWriteStrategy  # noqa: F811

    return [
        ClipboardWriteStrategy(
            "termux",
            lambda: command_writer(["termux-clipboard-set"], text),
        )
    ]
