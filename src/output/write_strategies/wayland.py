"""Wayland clipboard write strategies (wl-copy)."""


def build_strategies(text, command_writer):  # noqa: ANN202, ANN001, ANN002
    """Return clipboard write strategies for Wayland utilities.

    Args:
        text: The text to write to the clipboard.
        command_writer: Function that writes text by executing a command.

    Returns:
        List of ClipboardWriteStrategy instances.
    """
    from . import ClipboardWriteStrategy  # noqa: F811

    return [
        ClipboardWriteStrategy("wl-copy", lambda: command_writer(["wl-copy"], text)),
        ClipboardWriteStrategy(
            "wl-copy-primary",
            lambda: command_writer(["wl-copy", "--primary"], text),
        ),
    ]
