"""Cross-process locking for the shared notes document.

Every notes reader/writer uses the same re-entrant lock keyed by the resolved
document path. The OS-level lock lives in the user's runtime directory rather
than beside ``notes.json``, so git-backed notes repositories stay clean.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Iterator

_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[Path, "_InterProcessRLock"] = {}


def _lock_root() -> Path:
    """Return the private runtime directory that owns notes lock files."""
    configured = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    base = Path(configured) if configured else Path(tempfile.gettempdir()) / f"phrase-automation-{os.getuid()}"
    root = base / "phrase-automation" / "locks"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    return root


class _InterProcessRLock:
    """Combine a thread re-entrant lock with a Linux advisory file lock."""

    def __init__(self, document_path: Path):
        self.document_path = document_path
        digest = hashlib.sha256(os.fsencode(str(document_path))).hexdigest()
        self.lock_path = _lock_root() / f"{digest}.lock"
        self._thread_lock = threading.RLock()
        self._state = threading.local()

    def acquire(self) -> None:
        """Acquire the thread lock and, on first entry, the process lock."""
        self._thread_lock.acquire()
        depth = getattr(self._state, "depth", 0)
        if depth:
            self._state.depth = depth + 1
            return
        try:
            handle = self.lock_path.open("a+", encoding="utf-8")
            os.chmod(self.lock_path, 0o600)
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except Exception:
            self._thread_lock.release()
            raise
        self._state.handle = handle
        self._state.depth = 1

    def release(self) -> None:
        """Release one re-entrant level and unlock the file on final exit."""
        depth = getattr(self._state, "depth", 0)
        if depth <= 0:
            raise RuntimeError("cannot release an unlocked notes document")
        if depth == 1:
            handle = self._state.handle
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()
            del self._state.handle
            del self._state.depth
        else:
            self._state.depth = depth - 1
        self._thread_lock.release()

    def __enter__(self) -> "_InterProcessRLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.release()


def document_lock(path: str | os.PathLike[str]) -> _InterProcessRLock:
    """Return the shared re-entrant lock for ``path``.

    Args:
        path: Notes document whose read-modify-write operations are serialized.
    """
    key = Path(path).expanduser().resolve()
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, _InterProcessRLock(key))


@contextmanager
def document_locks(*paths: str | os.PathLike[str]) -> Iterator[None]:
    """Acquire several document locks in stable path order.

    Args:
        *paths: Documents participating in one copy or replacement operation.
    """
    ordered = sorted({Path(path).expanduser().resolve() for path in paths}, key=str)
    with ExitStack() as stack:
        for path in ordered:
            stack.enter_context(document_lock(path))
        yield
