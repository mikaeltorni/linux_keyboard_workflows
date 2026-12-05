"""X11 clipboard write strategies (xclip, xsel)."""


def build_strategies(text, command_writer):  # noqa: ANN202, ANN001, ANN002
    """Return clipboard write strategies for X11 utilities.

    Args:
        text: The text to write to the clipboard.
        command_writer: Function that writes text by executing a command.

    Returns:
        List of ClipboardWriteStrategy instances.
    """
    from . import ClipboardWriteStrategy  # noqa: F811

    return [
        ClipboardWriteStrategy(
            "xclip-clipboard",
            lambda: command_writer(["xclip", "-selection", "clipboard"], text),
        ),
        ClipboardWriteStrategy(
            "xclip-primary",
            lambda: command_writer(["xclip", "-selection", "primary"], text),
        ),
        ClipboardWriteStrategy(
            "xsel-clipboard",
            lambda: command_writer(["xsel", "--clipboard", "--input"], text),
        ),
        ClipboardWriteStrategy(
            "xsel-primary",
            lambda: command_writer(["xsel", "--primary", "--input"], text),
        ),
    ]
