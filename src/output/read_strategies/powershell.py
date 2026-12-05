"""PowerShell/Windows clipboard read strategies."""


def build_strategies(command_reader):  # noqa: ANN202, ANN001
    """Return clipboard read strategies for PowerShell environments.

    Args:
        command_reader: Function that reads clipboard text by executing a command.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811

    return [
        ClipboardReadStrategy(
            "powershell",
            lambda: command_reader(["powershell.exe", "-noprofile", "-command", "Get-Clipboard"]),
        ),
        ClipboardReadStrategy(
            "pwsh",
            lambda: command_reader(["pwsh", "-noprofile", "-command", "Get-Clipboard"]),
        ),
    ]
