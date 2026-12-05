"""Create private timestamped backups before user-requested note mutations."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil


def default_notes_backup_dir() -> Path:
    """Return the private XDG directory shared by note-mutation backups."""
    root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return root / "phrase-automation" / "note-backups"


def create_notes_backup(
    source: str | os.PathLike[str],
    *,
    backup_dir: str | os.PathLike[str] | None = None,
) -> Path:
    """Copy one notes document to a private timestamped backup.

    Args:
        source: Existing shared notes JSON document to copy byte-for-byte.
        backup_dir: Optional destination directory; defaults to the private XDG
            note-backups directory.

    Returns:
        Path to the mode-0600 backup created immediately before mutation.
    """
    source_path = Path(source)
    destination_dir = (
        Path(backup_dir) if backup_dir is not None else default_notes_backup_dir()
    )
    destination_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(destination_dir, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    destination = destination_dir / f"notes-{stamp}.json"
    shutil.copy2(source_path, destination)
    os.chmod(destination, 0o600)
    return destination


__all__ = ["create_notes_backup", "default_notes_backup_dir"]
