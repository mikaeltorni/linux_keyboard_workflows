"""Match notes to saved sessions that the caller has already read."""
from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import asdict
from typing import Any

from .. import native
from .handoff_notes import HandoffNote


def select_direct_registry_entries_by_note_id(
    registry: Sequence[dict[str, Any]],
    *,
    agents: Sequence[dict[str, Any]] | None = None,
    live_tmux: Collection[str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[str, ...]]]:
    """Choose the session launched for each note.

    Parameters: registry - saved sessions; agents - tracked agents; live_tmux - running terminals.
    Returns: sessions by note, and session ids of notes where several fit equally well.
    """
    print(f"registry={len(registry)} agents={len(agents or ())} live_tmux={live_tmux}")
    rows = list(registry)
    found = native.call("note_launches", registry=rows, agents=list(agents or ()), live=sorted(live_tmux or ()))
    selected = {note: rows[index] for note, index in found["selected"].items()}
    result = selected, {note: tuple(ids) for note, ids in found["ambiguous"].items()}
    print(f"selected={list(selected)} ambiguous={result[1]}")
    return result


def recovered_registry_entries_by_note_id(
    registry: Sequence[dict[str, Any]], handoff_notes: Sequence[HandoffNote],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Find sessions launched for the same task without naming the note.

    Parameters: registry - saved sessions; handoff_notes - unfinished notes.
    Returns: sessions by note, matched by launch command and by saved title. A session
        matched by title may be opened, but must not change the note's title or model.
    """
    print(f"registry={len(registry)} handoff_notes={len(handoff_notes)}")
    rows = list(registry)
    found = native.call("recovered_launches", registry=rows, notes=[asdict(note) for note in handoff_notes])
    result = tuple({note: rows[index] for note, index in found[kind].items()} for kind in ("command", "title"))
    print([list(group) for group in result])
    return result
