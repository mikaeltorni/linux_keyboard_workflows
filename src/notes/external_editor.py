"""Launch VS Code to edit a note and read the updated text back."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from ..debug_logger import DebugLogger

VSCODE_MISSING_MESSAGE = (
    "Install VS Code (the `code` CLI) to edit notes with Ctrl+E — "
    "https://code.visualstudio.com/"
)

LaunchEditor = Callable[[Sequence[str], Path], int]


def find_vscode_cli() -> str | None:
    """Return the path to the VS Code ``code`` executable, if available."""
    return shutil.which("code")


def _default_launch_editor(argv: Sequence[str], cwd: Path) -> int:
    """Run ``code --wait`` (or a test double) and return its exit code."""
    result = subprocess.run(
        list(argv),
        cwd=str(cwd),
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return int(result.returncode)


def _readback_temp_file(
    edit_path: Path,
    *,
    logger: DebugLogger | None,
    note_id: str,
) -> str | None:
    """Read the per-note temp file after ``code --wait`` returns.

    Retries briefly so a late editor flush is not mistaken for a failed edit.
    """
    last_error: OSError | None = None
    for attempt in range(5):
        try:
            return edit_path.read_text(encoding="utf-8")
        except OSError as error:
            last_error = error
            time.sleep(0.05 * (attempt + 1))
    if logger is not None and last_error is not None:
        logger.error(
            "external_editor.py:readback_failed",
            note_id=note_id,
            error=str(last_error),
        )
    return None


def edit_note_in_vscode(
    note_id: str,
    text: str,
    *,
    temp_dir: Path | None = None,
    launch_editor: LaunchEditor | None = None,
    logger: DebugLogger | None = None,
) -> str | None:
    """Open ``text`` in VS Code, wait for the editor to close, and read it back.

    Args:
        note_id: Stable note id used to name the temp file.
        text: Current note body written into the temp file before launch.
        temp_dir: Directory for the per-edit temp file; defaults to a private
            directory under the system temp folder.
        launch_editor: Injectable launcher (argv, cwd) -> exit code; defaults to
            invoking the real ``code --wait`` binary.
        logger: Optional debug logger for launch and readback events.

    Returns:
        The editor's returned text when ``code`` is available and the temp file
        can be read; ``None`` when the CLI is missing or the launch fails.
    """
    code = find_vscode_cli()
    # An injected launcher is a complete test/integration substitute for the
    # CLI, so it must remain usable on machines where VS Code is not installed.
    # Production calls still require the discovered executable.
    if code is None and launch_editor is None:
        if logger is not None:
            logger.warn("external_editor.py:missing_vscode")
        return None
    code = code or "code"

    launcher = launch_editor or _default_launch_editor
    base_dir = temp_dir or Path(tempfile.gettempdir()) / "phrase-automation-note-edits"
    base_dir.mkdir(parents=True, exist_ok=True)
    edit_path = base_dir / f"{note_id}.txt"
    edit_path.write_text(text, encoding="utf-8")

    argv = [code, "--wait", str(edit_path)]
    if logger is not None:
        logger.info(
            "external_editor.py:launch",
            note_id=note_id,
            path=str(edit_path),
        )
    exit_code = launcher(argv, base_dir)
    updated = _readback_temp_file(edit_path, logger=logger, note_id=note_id)
    if updated is None:
        if logger is not None:
            logger.warn(
                "external_editor.py:launch_failed",
                note_id=note_id,
                exit_code=exit_code,
            )
        return None
    if exit_code != 0 and logger is not None:
        logger.warn(
            "external_editor.py:launch_nonzero",
            note_id=note_id,
            exit_code=exit_code,
        )
    if logger is not None:
        logger.info("external_editor.py:readback", note_id=note_id)
    return updated
