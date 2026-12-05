"""Clipboard command execution utilities."""

import subprocess
from typing import Iterable

from ..base_component import BaseComponent


class ClipboardCommandExecutor(BaseComponent):
    """Executes clipboard-related external commands with timeout and error handling.

    Provides safe wrappers around subprocess calls for reading and writing
    clipboard text via platform-specific utilities (wl-copy, xclip, pbpaste, etc.).
    """

    COMMAND_TIMEOUT = 1.5  # seconds

    def __init__(self, logger=None):
        """
        Initialize the command executor with debug logging.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.log_entry("clipboard_commands.py_ClipboardCommandExecutor.__init__")

    def read_command(self, command: Iterable[str]) -> str | None:
        """Read clipboard text by executing an external command.

        Args:
            command: List of command arguments to execute.

        Returns:
            Stripped clipboard text on success, None on failure (command not found,
            non-zero exit code, timeout, or other subprocess error).
        """
        self.log_entry(
            "clipboard_commands.py_read_command",
            command=list(command),
        )
        try:
            result = subprocess.run(
                list(command),
                capture_output=True,
                text=True,
                check=False,
                timeout=self.COMMAND_TIMEOUT,
            )
        except FileNotFoundError:
            return None
        except (subprocess.SubprocessError, OSError):
            return None

        if result.returncode != 0:
            return None

        content = (result.stdout or "").strip()
        return content

    def write_command(self, command: Iterable[str], text: str) -> bool:
        """Write clipboard text by executing an external command.

        Args:
            command: List of command arguments to execute.
            text: The text to write to the clipboard.

        Returns:
            True if the command succeeded (exit code 0), False otherwise.
        """
        self.log_entry(
            "clipboard_commands.py_write_command",
            command=list(command),
            text_length=len(text),
        )
        try:
            # Discard stdout/stderr rather than capturing them: wl-copy and
            # xclip daemonize to keep serving the selection, and a captured pipe
            # is inherited by that long-lived child, so subprocess.run() would
            # block on it until the timeout (multi-second paste latency).
            # Redirecting to DEVNULL lets the parent's exit be observed at once.
            result = subprocess.run(
                list(command),
                input=text,
                text=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=self.COMMAND_TIMEOUT,
            )
        except FileNotFoundError:
            return False
        except (subprocess.SubprocessError, OSError):
            return False

        return result.returncode == 0
