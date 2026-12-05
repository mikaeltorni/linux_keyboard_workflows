"""Bounded, process-safe writer for opt-in overlay protocol diagnostics."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path

OVERLAY_DEBUG_MAX_BYTES = 5 * 1024 * 1024


def append_debug_line(
    path: str | os.PathLike[str],
    line: str,
    *,
    max_bytes: int = OVERLAY_DEBUG_MAX_BYTES,
) -> None:
    """Append one line while keeping the shared debug file size bounded."""
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(resolved, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        with os.fdopen(descriptor, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            if os.fstat(handle.fileno()).st_mode & 0o777 != 0o600:
                os.fchmod(handle.fileno(), 0o600)
            encoded_size = len(line.encode("utf-8"))
            if os.fstat(handle.fileno()).st_size + encoded_size > max_bytes:
                handle.seek(0)
                handle.truncate()
            handle.write(line)
            handle.flush()
    except Exception:
        try:
            os.close(descriptor)
        except OSError:
            pass
