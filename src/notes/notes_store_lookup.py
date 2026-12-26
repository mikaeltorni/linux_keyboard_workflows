"""Find one stored note inside a notes document collection."""

from __future__ import annotations

import sys
from typing import Any, Iterable

from .. import native
from .notes_store_NoteEntry import NoteEntry
from .notes_store_normalize import _note_entry_from_value


def find_note(values: Iterable[dict[str, Any]], note_id: str) -> NoteEntry | None:
    """Return the first stored note selected by the native id owner.

    Parameters: values - raw note dictionaries of one collection; note_id - stable id to match.
    Returns: the note view, or None when no stored note has that id.
    """
    print(f"values=<private> note_id={note_id!r}", file=sys.stderr)
    for value in values:
        index = native.call(
            "notes_find",
            ids=[value["id"]],
            note_id=note_id,
        )
        if index is not None:
            result = _note_entry_from_value(value)
            print(f"result_id={result.id}", file=sys.stderr)
            return result
    print("result_id=None", file=sys.stderr)
    return None
