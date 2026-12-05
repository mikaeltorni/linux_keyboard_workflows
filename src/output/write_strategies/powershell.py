"""PowerShell/Windows clipboard write strategies."""


def build_strategies(text, command_writer):  # noqa: ANN202, ANN001, ANN002
    """Return clipboard write strategies for PowerShell environments.

    Args:
        text: The text to write to the clipboard.
        command_writer: Function that writes text by executing a command.

    Returns:
        List of ClipboardWriteStrategy instances.
    """
    from . import ClipboardWriteStrategy  # noqa: F811

    escaped = text.replace("'", "''")
    return [
        ClipboardWriteStrategy(
            "powershell",
            lambda: command_writer(
                ["powershell.exe", "-noprofile", "-command", "Set-Clipboard"], text
            ),
        ),
        ClipboardWriteStrategy(
            "pwsh",
            lambda: command_writer(
                ["pwsh", "-noprofile", "-command", f"Set-Clipboard -Value '{escaped}'"], text
            ),
        ),
    ]
