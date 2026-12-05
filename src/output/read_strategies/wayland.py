"""Wayland clipboard read strategies (wl-paste)."""


def build_strategies(command_reader):  # noqa: ANN202, ANN001
    """Return clipboard read strategies for Wayland utilities.

    Args:
        command_reader: Function that reads clipboard text by executing a command.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811

    return [
        ClipboardReadStrategy("wl-paste", lambda: command_reader(["wl-paste", "-n"])),
        ClipboardReadStrategy("wl-paste", lambda: command_reader(["wl-paste"])),
        ClipboardReadStrategy(
            "wl-paste-primary",
            lambda: command_reader(["wl-paste", "-n", "--primary"]),
        ),
        ClipboardReadStrategy(
            "wl-paste-primary",
            lambda: command_reader(["wl-paste", "--primary"]),
        ),
    ]
