"""Decode state files again only after they change on disk."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FileSignature = tuple[int, int, int, int]
_DOCUMENTS: dict[str, tuple[FileSignature, Any]] = {}


def file_signature(path: Path) -> FileSignature:
    """Return the values that change whenever a file is rewritten or replaced.

    Parameters: path - existing file.
    Returns: inode, size, modification time and change time.
    """
    # No trace here: background pollers call this several times a second.
    status = path.stat()
    return status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns


def read_json_document(path: Path) -> Any:
    """Return a decoded JSON file, reusing the last result while it is unchanged.

    The result is shared between callers and threads, so nobody may modify it.
    A missing, unreadable or malformed file raises exactly as an uncached read.

    Parameters: path - JSON file to read.
    Returns: the decoded, read-only document.
    """
    # No trace here: background pollers call this several times a second.
    key = str(path)
    try:
        signature = file_signature(path)
        cached = _DOCUMENTS.get(key)
        if cached is not None and cached[0] == signature:
            return cached[1]
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _DOCUMENTS.pop(key, None)
        raise
    # The signature predates the read, so a write in between is read again.
    _DOCUMENTS[key] = (signature, document)
    return document
