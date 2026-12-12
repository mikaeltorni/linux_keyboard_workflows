"""Non-waiting Cursor launcher used after suspending the review overlay."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


class CursorLaunchError(RuntimeError):
    """Raised when the Cursor command is unavailable or cannot be started."""


def launch_cursor(path: Path, line: int, *, logger=None) -> subprocess.Popen:
    """Launch Cursor.
    Parameters: path - file; line - destination; logger - optional application logger.
    Returns: process.
    """
    print(f"{path=} {line=} {logger=}")
    executable = shutil.which("cursor")
    if not executable:
        raise CursorLaunchError("Cursor CLI 'cursor' was not found on PATH")
    target_line = max(int(line), 1)
    try:
        process = subprocess.Popen(
            [executable, "--goto", f"{path}:{target_line}:1"],
            cwd=str(path.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as error:
        raise CursorLaunchError(f"Could not launch Cursor: {error}") from error
    if logger is not None:
        logger.info(
            "code_review/cursor.py:launch",
            path=str(path),
            line=target_line,
            pid=process.pid,
        )
    print(process)
    return process
