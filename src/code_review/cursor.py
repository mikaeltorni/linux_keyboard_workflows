"""Non-waiting Cursor launcher used after suspending the review overlay."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


class CursorLaunchError(RuntimeError):
    """Raised when the Cursor command is unavailable or cannot be started."""


def launch_cursor(path: Path, line: int, *, logger=None) -> subprocess.Popen:
    """Open the Git checkout and navigate to an existing file in Grok Build or Cursor.
    Parameters: path - file; line - destination; logger - optional application logger.
    Returns: process.
    """
    print(f"{path=} {line=} {logger=}")
    executable = shutil.which("grok-build") or shutil.which("cursor")
    if not executable:
        raise CursorLaunchError("Grok Build or Cursor CLI was not found on PATH")
    root = next((directory for directory in path.parents if (directory / ".git").exists()), None)
    require_checkout(root, path)
    # Classic windows match the canonical folder URI before opening files.
    # --reuse-window alone can replace a different, last-active workspace.
    path = root.resolve() / path.relative_to(root)
    root = root.resolve()
    target_line = max(int(line), 1)
    try:
        process = subprocess.Popen(
            [executable, "--classic", str(root), *(["--goto", f"{path}:{target_line}:1"] if path.is_file() else [])],
            cwd=str(root),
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


def require_checkout(root: Path | None, path: Path) -> None:
    """Reject missing repositories and symlinks escaping the checkout.
    Parameters: root - discovered Git root; path - requested file.
    Returns: None.
    """
    print(f"{root=} {path=}")
    if root is None or not path.resolve().is_relative_to(root.resolve()):
        raise CursorLaunchError("No matching checkout for the selected file")
    print(None)
