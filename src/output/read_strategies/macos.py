"""macOS clipboard read strategies (pbpaste)."""


def build_strategies(command_reader):  # noqa: ANN202, ANN001
    """Return clipboard read strategies for macOS utilities.

    Args:
        command_reader: Function that reads clipboard text by executing a command.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811

    return [ClipboardReadStrategy("pbpaste", lambda: command_reader(["pbpaste"]))]
