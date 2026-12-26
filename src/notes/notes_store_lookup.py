"""Find one stored note inside a notes document collection."""

from __future__ import annotations

from typing import Any, Iterable

from .. import native
from .notes_store_NoteEntry import NoteEntry
from .notes_store_normalize import _note_entry_from_value


def find_note(values: Iterable[dict[str, Any]], note_id: str) -> NoteEntry | None:
    """Return the first stored note selected by the native id owner.

    Parameters: values - raw note dictionaries of one collection; note_id - stable id to match.
    Returns: the note view, or None when no stored note has that id.
    """
    # No trace: store edits call this under the lock and note text is private.
    for value in values:
        index = native.call(
            "notes_find",
            ids=[value["id"]],
            note_id=note_id,
            quiet=True,
        )
        if index is not None:
            return _note_entry_from_value(value)
    return None
