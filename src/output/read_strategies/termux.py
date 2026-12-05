"""Termux Android clipboard read strategies."""


def build_strategies(command_reader):  # noqa: ANN202, ANN001
    """Return clipboard read strategies for Termux environments.

    Args:
        command_reader: Function that reads clipboard text by executing a command.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811

    return [ClipboardReadStrategy("termux", lambda: command_reader(["termux-clipboard-get"]))]
