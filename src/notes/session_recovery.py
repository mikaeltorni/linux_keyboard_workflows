"""Recognize unflushed atomic Notes writes without relying on file timestamps."""

import hashlib
import json
import os
import sys
import tempfile
import threading
from contextlib import nullcontext
from pathlib import Path

from .. import native
from .document_lock import document_locks


def replace_bytes(path: Path, data: bytes) -> None:
    """Publish a complete file even if the app stops during the copy.
    Parameters: path - destination; data - private serialized bytes.
    Returns: None
    """
    print(f"path={path} data=<private:{len(data)}>", file=sys.stderr)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(handle.name, path)
        finally:
            Path(handle.name).unlink(missing_ok=True)
    print(None, file=sys.stderr)


def destination_key(persisted: Path) -> str:
    """Identify a configured document without storing its path in local metadata.
    Parameters: persisted - configured document.
    Returns: stable destination key.
    """
    print(f"persisted={persisted}", file=sys.stderr)
    key = hashlib.sha256(os.fsencode(persisted.resolve())).hexdigest()
    print(key, file=sys.stderr)
    return key


def checkpoint(session: Path, persisted: Path, *, flush: bool) -> None:
    """Copy in the requested direction and remember the shared contents.
    Parameters: session - working file; persisted - configured document; flush - copy to persistent storage.
    Returns: None
    """
    print(f"session={session} persisted={persisted} flush={flush}", file=sys.stderr)
    source, destination = (session, persisted) if flush else (persisted, session)
    digest = b""
    if source.exists():
        data = source.read_bytes()
        replace_bytes(destination, data)
        digest = hashlib.sha256(data).digest()
    marker = session.with_name(f".{session.name}.baseline")
    replace_bytes(marker, destination_key(persisted).encode() + digest)
    print(None, file=sys.stderr)


def dirty_notes(sync) -> bool:
    """Check only the managed document, including staged or newly created notes.
    Parameters: sync - Notes Git synchronizer.
    Returns: whether the document differs from HEAD.
    """
    print(f"sync={object.__repr__(sync)}", file=sys.stderr)
    dirty = bool(sync.config.repo_dir and sync._git_stdout(
        ["git", "status", "--porcelain", "--", "notes.json"]
    ))
    print(dirty, file=sys.stderr)
    return dirty


def restore_pending(session: Path, persisted: Path, previous: bytes, flushed: bool) -> bool:
    """Apply local edits over the pulled document, preserving independent additions.
    Parameters: session - working file; persisted - configured document; previous - last shared digest; flushed - shutdown wrote uncommitted changes.
    Returns: whether this session had local edits to recover.
    """
    print(f"session={session} persisted={persisted} previous=<digest> flushed={flushed}", file=sys.stderr)
    local = session.read_bytes()
    pending = flushed or hashlib.sha256(local).digest() != previous
    if pending:
        saved = persisted.read_bytes() if persisted.exists() else None
        if local != saved:
            document = json.loads(local)
            if saved and hashlib.sha256(saved).digest() != previous:
                merged = native.call("merge_notes", target=document, source=json.loads(saved))
                if merged["changed"]:
                    local = (json.dumps(merged["document"], ensure_ascii=False, indent=2) + "\n").encode()
            replace_bytes(persisted, local)
    print(pending, file=sys.stderr)
    return pending


def start_session(session: Path, persisted: Path, sync, seed, logger, draft_factory):
    """Preserve the previous session across startup pull and seed the new one.
    Parameters: session - working file; persisted - configured document; sync - optional Git sync; seed - session copy operation; logger - app diagnostics; draft_factory - editor checkpoint loader.
    Returns: the shared draft cache for the active editor.
    """
    print(f"session={session} persisted={persisted} sync={sync} seed={seed} logger={logger} draft_factory={draft_factory}", file=sys.stderr)
    baseline = session.with_name(f".{session.name}.baseline")
    key = destination_key(persisted)
    owner = key.encode()
    with sync.transaction() if sync else nullcontext():
        marker = baseline.read_bytes() if baseline.exists() else b""
        managed = marker.startswith(owner) and session.exists()
        flushed = bool(
            managed and sync and persisted.exists()
            and session.read_bytes() == persisted.read_bytes() and dirty_notes(sync)
        )
        # Pull first. A stash conflict can otherwise replace the interrupted
        # edit with the incoming text for the same stable note ID.
        if sync is not None:
            sync.pull()
        with document_locks(session, persisted):
            pending = managed and restore_pending(session, persisted, marker[len(owner):], flushed)
            drafts = draft_factory(session.with_name(f".{session.name}.{key}.drafts"))
            edited = drafts.recover_edits(persisted)
            if (pending or edited) and sync is not None:
                sync.resume_pending_session()
            seed(persisted, session, logger=logger)
            if edited:
                drafts.journal.publish(drafts.entries)
    print(drafts, file=sys.stderr)
    return drafts


def pending_commit(sync) -> threading.Thread | None:
    """Prepare a path-only commit without flushing the next session into it.
    Parameters: sync - Notes Git synchronizer after startup pull.
    Returns: unstarted background worker for dirty managed notes, otherwise None.
    """
    print(f"sync={object.__repr__(sync)}", file=sys.stderr)
    worker = None
    if sync.config.auto_commit and dirty_notes(sync):
        worker = threading.Thread(
            target=sync.record_artifact_change,
            args=("Recover pending Notes edits", "notes.json"),
            name="notes-session-recovery",
            daemon=True,
        )
    print(worker, file=sys.stderr)
    return worker
