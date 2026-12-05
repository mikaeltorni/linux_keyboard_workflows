"""Additive, forward-compatible merges for shared notes documents."""

from __future__ import annotations

import copy
import json
from typing import Any

# Collections owned by the notes store. A remote note already present in any
# collection is not resurrected into another collection during a pull.
NOTE_COLLECTIONS = (
    "current_notes",
    "in_progress_notes",
    "scheduled_notes",
    "blocked_notes",
    "used_notes",
    "done_notes",
)

_NOTE_METADATA_FIELDS = (
    "created_at",
    "deadline",
    "event_date",
    "notify_before",
    "notify",
    "notified_at",
    "priority",
    "project",
)


def _stable_item_key(value: Any) -> str:
    """Return a deterministic comparison key for an arbitrary JSON value."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _merge_unknown_value(target: Any, source: Any) -> tuple[Any, bool]:
    """Merge source-only nested data without overwriting local values."""
    if isinstance(target, dict) and isinstance(source, dict):
        changed = False
        result = copy.deepcopy(target)
        for key, value in source.items():
            if key not in result:
                result[key] = copy.deepcopy(value)
                changed = True
                continue
            merged, value_changed = _merge_unknown_value(result[key], value)
            if value_changed:
                result[key] = merged
                changed = True
        return result, changed
    if isinstance(target, list) and isinstance(source, list):
        result = copy.deepcopy(target)
        known = {_stable_item_key(item) for item in result}
        changed = False
        for item in source:
            key = _stable_item_key(item)
            if key not in known:
                result.append(copy.deepcopy(item))
                known.add(key)
                changed = True
        return result, changed
    return target, False


def _note_match(target_note: dict[str, Any], source_note: dict[str, Any]) -> bool:
    """Return whether two note entries represent the same user note."""
    target_id = target_note.get("id")
    source_id = source_note.get("id")
    if target_id and source_id:
        return target_id == source_id
    return target_note.get("text") == source_note.get("text")


def _collection_item_match(target: Any, source: Any) -> bool:
    """Return whether two project/tag/group entries identify one item."""
    if isinstance(target, dict) and isinstance(source, dict):
        if target.get("id") and target.get("id") == source.get("id"):
            return True
        if target.get("name") and target.get("name") == source.get("name"):
            return True
    return target == source


def merge_notes_documents(target: dict[str, Any], source: dict[str, Any]) -> bool:
    """Add remote notes to a local document without destructive normalization.

    The local document is authoritative when a note exists in both copies or
    has moved between collections. Remote-only notes, projects, tags, groups,
    and unknown top-level data are appended. Missing legacy metadata is filled
    from the remote copy, while the opaque ``version`` field is never changed.

    Args:
        target: Local document that is modified in place.
        source: Remote document used as an additive source.

    Returns:
        ``True`` when ``target`` changed.
    """
    changed = False

    # Merge arbitrary top-level fields first, except collections handled below
    # and ``version``, which is legacy metadata rather than a coordination gate.
    handled = set(NOTE_COLLECTIONS) | {"projects", "tags", "groups", "version"}
    for key, value in source.items():
        if key in handled:
            continue
        if key not in target:
            target[key] = copy.deepcopy(value)
            changed = True
            continue
        merged, value_changed = _merge_unknown_value(target[key], value)
        if value_changed:
            target[key] = merged
            changed = True

    for collection in NOTE_COLLECTIONS:
        target_notes = target.setdefault(collection, [])
        existing_notes = [
            note
            for name in NOTE_COLLECTIONS
            for note in target.get(name, [])
            if isinstance(note, dict)
        ]
        for source_note in source.get(collection, []):
            if not isinstance(source_note, dict):
                continue
            match = next(
                (note for note in existing_notes if _note_match(note, source_note)),
                None,
            )
            if match is not None:
                for field in _NOTE_METADATA_FIELDS:
                    if match.get(field) in (None, "") and source_note.get(field) not in (None, ""):
                        match[field] = copy.deepcopy(source_note[field])
                        changed = True
                for key, value in source_note.items():
                    if key not in match:
                        match[key] = copy.deepcopy(value)
                        changed = True
                continue
            target_notes.append(copy.deepcopy(source_note))
            existing_notes.append(target_notes[-1])
            changed = True

    for field in ("projects", "tags", "groups"):
        target_values = target.setdefault(field, [])
        for value in source.get(field, []):
            if any(_collection_item_match(existing, value) for existing in target_values):
                continue
            target_values.append(copy.deepcopy(value))
            changed = True

    return changed
