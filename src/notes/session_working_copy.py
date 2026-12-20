"""Gitignored session working copy for the structured notes document.

During a running service the notes stores read and write a temp copy under
``.notes-session/``; on startup it is seeded from the persisted path and on
service shutdown (or immediately before a git notes commit) it is flushed back.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from ..debug_logger import DebugLogger
from .document_lock import document_locks

SESSION_DIR_NAME = ".notes-session"
SESSION_FILE_NAME = "notes.json"


def session_working_copy_path(project_root: Path) -> Path:
    """Return the gitignored session ``notes.json`` path for ``project_root``."""
    return project_root / SESSION_DIR_NAME / SESSION_FILE_NAME


def resolve_session_working_copy_path(
    project_root: Path,
    *,
    env: os._Environ[str] | None = None,
) -> Path:
    """Resolve the session path, honoring ``PHRASE_AUTOMATION_NOTES_SESSION_FILE``."""
    environment = os.environ if env is None else env
    override = environment.get("PHRASE_AUTOMATION_NOTES_SESSION_FILE")
    if override:
        return Path(override)
    return session_working_copy_path(project_root)


def seed_session_working_copy(
    persisted_path: Path,
    session_path: Path,
    *,
    logger: DebugLogger | None = None,
) -> None:
    """Copy the persisted document into the session working copy on startup.

    When the persisted file is missing the session file is left unchanged so an
    existing session copy from an earlier run can still be used until the next
    flush.
    Parameters: persisted_path - configured document; session_path - active copy; logger - optional diagnostics.
    Returns: None
    """
    print(f"persisted_path={persisted_path} session_path={session_path} logger={logger}", file=sys.stderr)
    if not persisted_path.exists():
        if logger is not None:
            logger.info(
                "session_working_copy.py:seed_skip",
                persisted=str(persisted_path),
                session=str(session_path),
            )
        print(None, file=sys.stderr)
        return
    with document_locks(persisted_path, session_path):
        session_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(persisted_path, session_path)
    if logger is not None:
        logger.info(
            "session_working_copy.py:seed",
            persisted=str(persisted_path),
            session=str(session_path),
        )
    print(None, file=sys.stderr)


def flush_session_working_copy(
    session_path: Path,
    persisted_path: Path,
    *,
    logger: DebugLogger | None = None,
) -> bool:
    """Write the session working copy back to the persisted path.

    Parameters: persisted_path - configured document; session_path - active copy; logger - optional diagnostics.
    Returns: whether a session document was copied.
    """
    print(f"persisted_path={persisted_path} session_path={session_path} logger={logger}", file=sys.stderr)
    if not session_path.exists():
        if logger is not None:
            logger.info(
                "session_working_copy.py:flush_skip",
                session=str(session_path),
            )
        print(False, file=sys.stderr)
        return False
    with document_locks(session_path, persisted_path):
        persisted_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(session_path, persisted_path)
    if logger is not None:
        logger.info(
            "session_working_copy.py:flush",
            session=str(session_path),
            persisted=str(persisted_path),
        )
    print(True, file=sys.stderr)
    return True
