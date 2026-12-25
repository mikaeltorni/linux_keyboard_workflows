"""Notes storage and deadline phrases for the note commands."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ..debug_logger import DebugLogger
from .date_phrase import parse_local
from .in_progress_cli import _resolve_notes_storage, resolve_project_dir
from .notes_store import NotesStore



def _tool_store(
    *,
    notes_file: str | Path | None,
    project_dir: str | Path | None,
    logger: DebugLogger,
    collection: str = "current_notes",
) -> tuple[Path, NotesStore]:
    """Resolve the current-notes store used by an agent command.

    Args:
        notes_file: Exact JSON document override, primarily for tests and
            explicit shared-store calls.
        project_dir: Phrase Automation checkout used for normal storage
            resolution when ``notes_file`` is omitted.
        logger: Shared repository logger.
        collection: Editable collection the returned store addresses.

    Returns:
        The exact document path and a ``current_notes`` store.
    """
    if notes_file is not None:
        path = Path(notes_file).expanduser()
        if path.suffix == ".txt":
            path = path.with_suffix(".json")
        return path, NotesStore(path, collection=collection, logger=logger)

    root = resolve_project_dir(Path(project_dir) if project_dir is not None else None)
    path, resolved = _resolve_notes_storage(root, logger=logger)
    return path, NotesStore(
        path,
        collection=collection,
        logger=logger,
        sync=resolved.sync,
        legacy_current_path=resolved.legacy_current_path,
        legacy_used_path=resolved.legacy_used_path,
    )


def resolve_deadline(
    value: str | datetime | None,
    *,
    now: datetime | None = None,
) -> str | datetime | None:
    """Resolve an ISO value or natural-language task deadline.

    Args:
        value: ISO datetime, phrase such as ``tomorrow``/``monday``, explicit
            ``datetime``, or ``None`` to clear.
        now: Local reference time for relative phrases.

    Returns:
        A timezone-aware datetime/string accepted by :class:`NotesStore`, or
        ``None`` when clearing.

    Raises:
        ValueError: If the phrase cannot be parsed locally.
    """
    if value is None or isinstance(value, datetime):
        return value
    raw = value.strip()
    if not raw:
        raise ValueError("deadline must not be blank")
    reference = (now or datetime.now().astimezone()).astimezone()
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        parsed = None
    if parsed is not None:
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=reference.tzinfo)
    result = parse_local(raw, now=reference, kind="deadline")
    if not result.ok or result.start is None:
        raise ValueError(f"could not parse deadline phrase: {raw}")
    # The UTC offset on that date can differ from today's.
    return result.start.replace(tzinfo=None).astimezone() if now is None else result.start


__all__ = ["resolve_deadline"]
