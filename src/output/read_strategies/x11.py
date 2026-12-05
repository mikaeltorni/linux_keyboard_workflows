"""X11 clipboard read strategies (xclip, xsel)."""


def build_strategies(command_reader):  # noqa: ANN202, ANN001
    """Return clipboard read strategies for X11 utilities.

    Args:
        command_reader: Function that reads clipboard text by executing a command.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811

    return [
        ClipboardReadStrategy(
            "xclip-clipboard",
            lambda: command_reader(["xclip", "-selection", "clipboard", "-o"]),
        ),
        ClipboardReadStrategy(
            "xclip-primary",
            lambda: command_reader(["xclip", "-selection", "primary", "-o"]),
        ),
        ClipboardReadStrategy(
            "xsel-clipboard",
            lambda: command_reader(["xsel", "--clipboard", "--output"]),
        ),
        ClipboardReadStrategy(
            "xsel-primary",
            lambda: command_reader(["xsel", "--primary", "--output"]),
        ),
    ]
