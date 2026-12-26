"""Consume ACC-published agent lifecycle status for notes badges.

Agent Command Center owns continuous phase derivation and Kitty outline I/O.
Phrase automation only *reads* the additive snapshot under the shared tracker
state dir so PA reloads never clear outlines or become the sole phase owner.

Snapshot path (ACC)::

    $ACC_TRACKER_STATE_DIR/agent_status_snapshot.json

Expected keys (forward-compatible; unknown keys ignored)::

    by_note_id: { note_id: { phase, last_activity_at, last_worked_at,
                            run_token, kind, ... } }
    entries: [ { note_id, phase, run_active, run_started_at, tmux_name, ... } ]

When ``by_note_id`` holds a stale DONE row and ``entries`` still has a live
run for the same note (``run_active`` / ``RUNNING`` / a tmux-backed row), the
live entry wins so notes never mark a running ACC agent as DONE.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..debug_logger import get_logger
from ..json_document_cache import read_json_document
from .iso_timestamps import parse_iso_utc
from .status import AgentRunPhase, AgentRunStatus
from .tracker_state import default_state_dir

logger = get_logger(__name__, "published_status.log")

SNAPSHOT_FILENAME = "agent_status_snapshot.json"
# Snapshot older than this is treated as missing so a dead ACC does not freeze
# badges forever; local derivation remains the fallback.
DEFAULT_MAX_SNAPSHOT_AGE_SECONDS = 30.0


def published_snapshot_path(state_dir: Path | None = None) -> Path:
    """Return the ACC agent status snapshot path."""
    return (state_dir or default_state_dir()) / SNAPSHOT_FILENAME


def edited_worktrees(row: Mapping[str, Any]) -> tuple[str, ...]:
    """Read the exact edited checkout paths published for one session.

    Parameters: row - ACC status row for the selected terminal.
    Returns: ordered absolute checkout paths, empty when evidence is unavailable.
    """
    print(f"row={object.__repr__(row)}")
    paths = row.get("review_worktrees")
    result = tuple(dict.fromkeys(
        path for path in paths if isinstance(path, str) and Path(path).is_absolute()
    )) if isinstance(paths, list) else ()
    print(result)
    return result


def published_worktree_features(row: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
    """Read the feature each edited checkout was established for.

    Parameters: row - ACC status row for one terminal.
    Returns: absolute checkout paths paired with their feature names, empty when none are published.
    """
    print(f"row={object.__repr__(row)}")
    features = row.get("review_worktree_features")
    result = tuple(
        (path, name.strip()) for path, name in features.items()
        if isinstance(path, str) and Path(path).is_absolute() and isinstance(name, str) and name.strip()
    ) if isinstance(features, dict) else ()
    print(result)
    return result


def read_published_snapshot(
    path: Path | None = None,
) -> dict[str, Any]:
    """Load ACC snapshot JSON; empty structure when missing or invalid.

    Args:
        path: Explicit snapshot path; defaults to tracker state dir.

    Returns:
        Parsed dict with at least ``by_note_id`` when present.
    """
    target = path or published_snapshot_path()
    try:
        raw = read_json_document(target)
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def snapshot_is_fresh(
    snapshot: dict[str, Any],
    *,
    now: datetime | None = None,
    max_age_seconds: float = DEFAULT_MAX_SNAPSHOT_AGE_SECONDS,
) -> bool:
    """Return whether ``updated_at`` is recent enough to trust.

    Args:
        snapshot: ACC snapshot document.
        now: Reference clock.
        max_age_seconds: Maximum age before falling back to local derivation.

    Returns:
        True when the snapshot should be used for badge phases.
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    updated = parse_iso_utc(snapshot.get("updated_at"))
    if updated is None:
        return False
    age = (reference - updated).total_seconds()
    return 0.0 <= age <= max(float(max_age_seconds), 0.0)
