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


def _parse_phase(value: object) -> AgentRunPhase | None:
    text = str(value or "").strip().upper()
    if not text:
        return None
    try:
        return AgentRunPhase(text)
    except ValueError:
        return None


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


def _row_liveness(row: dict[str, Any]) -> tuple[int, int]:
    """Return a comparable liveness key for one ACC snapshot row.

    Live runs (``run_active`` or ``RUNNING``) rank above idle rows; a tmux
    session ranks above a detached/empty terminal so a stale DONE ``by_note_id``
    row cannot hide the live entry ACC still publishes.
    """
    phase = str(row.get("phase") or "").strip().upper()
    live = 1 if bool(row.get("run_active")) or phase == "RUNNING" else 0
    tmux = 1 if str(row.get("tmux_name") or "").strip() else 0
    return live, tmux


def _status_from_row(
    row: dict[str, Any],
    *,
    reference: datetime,
) -> AgentRunStatus | None:
    """Build a monitor status from one ACC snapshot row, or None if invalid."""
    phase = _parse_phase(row.get("phase"))
    if phase is None:
        return None
    if bool(row.get("run_active")) and phase in {AgentRunPhase.DONE, AgentRunPhase.DRAFT}:
        logger.debug(
            "ACC run_active overrides %s to RUNNING note_id=%s",
            phase.value,
            str(row.get("note_id") or ""),
        )
        phase = AgentRunPhase.RUNNING
    estimate = row.get("task_time_estimate")
    label = ""
    if isinstance(estimate, dict) and estimate.get("status") in ("estimated", "learning", "overrun"):
        candidate = estimate.get("label")
        if isinstance(candidate, str):
            label = " ".join(candidate.split())
    activity = parse_iso_utc(row.get("last_activity_at")) or reference
    return AgentRunStatus(
        phase=phase,
        last_activity_at=activity,
        last_worked_at=parse_iso_utc(row.get("last_worked_at")),
        run_token=str(row.get("run_token") or "").strip(),
        kind=str(row.get("kind") or "").strip(),
        run_started_at=parse_iso_utc(row.get("run_started_at")),
        queued_reset_at=parse_iso_utc(row.get("queued_reset_at")),
        task_time_estimate_label=label,
        goal_active=row.get("goal_active") is True,
    )


def statuses_from_published_snapshot(
    snapshot: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, AgentRunStatus]:
    """Map ACC snapshot rows into PA :class:`AgentRunStatus` values.

    ``by_note_id`` is the default view. ``entries`` can replace a stale idle
    row when ACC still publishes a live run for the same note.

    Args:
        snapshot: ACC-published document (or a fixture).
        now: Fallback clock when a row lacks ``last_activity_at``.

    Returns:
        note_id → status for rows with a known phase.
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    rows_by_note: dict[str, dict[str, Any]] = {}
    by_note = snapshot.get("by_note_id")
    if isinstance(by_note, dict):
        for note_id, row in by_note.items():
            nid = str(note_id or "").strip()
            if nid and isinstance(row, dict):
                rows_by_note[nid] = row
    entries = snapshot.get("entries")
    if isinstance(entries, list):
        for row in entries:
            if not isinstance(row, dict):
                continue
            nid = str(row.get("note_id") or "").strip()
            if not nid:
                continue
            existing = rows_by_note.get(nid)
            if existing is None or _row_liveness(row) > _row_liveness(existing):
                if existing is not None:
                    logger.info(
                        "published_status.py:prefer_live_acc_row note_id=%s "
                        "from_phase=%s to_phase=%s run_active=%s",
                        nid,
                        existing.get("phase") or "",
                        row.get("phase") or "",
                        bool(row.get("run_active")),
                    )
                rows_by_note[nid] = row
    result: dict[str, AgentRunStatus] = {}
    for nid, row in rows_by_note.items():
        status = _status_from_row(row, reference=reference)
        if status is not None:
            result[nid] = status
    return result


def load_published_note_statuses(
    *,
    state_dir: Path | None = None,
    now: datetime | None = None,
    max_age_seconds: float = DEFAULT_MAX_SNAPSHOT_AGE_SECONDS,
    path: Path | None = None,
) -> dict[str, AgentRunStatus]:
    """Read ACC-published statuses when the snapshot is present and fresh.

    Args:
        state_dir: Tracker state directory override.
        now: Reference clock for freshness and missing activity.
        max_age_seconds: Freshness window.
        path: Explicit snapshot path (tests).

    Returns:
        note_id → status, or empty when ACC has not published recently.
    """
    snapshot_file = path or published_snapshot_path(state_dir)
    snapshot = read_published_snapshot(snapshot_file)
    if not snapshot:
        return {}
    if not snapshot_is_fresh(
        snapshot, now=now, max_age_seconds=max_age_seconds
    ):
        return {}
    return statuses_from_published_snapshot(snapshot, now=now)


def merge_published_statuses(
    local: dict[str, AgentRunStatus],
    published: dict[str, AgentRunStatus],
    *,
    session_by_note: Mapping[str, str] | None = None,
) -> dict[str, AgentRunStatus]:
    """Prefer ACC-published rows; keep local-only notes as fallback.

    Published rows own both phase and run start. An absent published start
    means ACC has no active run clock; inheriting a local process or session
    start would invent one. The published ``/goal`` flag is retained, while a
    locally detected Claude status line can still add it. If ACC owns a live
    session for one note, local
    aliases of that session cannot also claim its activity as their run.

    Args:
        local: Statuses derived inside phrase_automation.
        published: Statuses from ACC snapshot.
        session_by_note: Live tmux session links used to identify aliases.

    Returns:
        Combined map with published phase and timer winning on key conflicts,
        plus any locally detected ``/goal`` flag.
    """
    if not published:
        return dict(local)
    merged = dict(local)
    linked_sessions = session_by_note or {}
    acc_owned_sessions = {
        linked_sessions[note_id]
        for note_id in published
        if linked_sessions.get(note_id)
    }
    for note_id, status in local.items():
        if (
            note_id not in published
            and status.phase is not AgentRunPhase.DONE
            and linked_sessions.get(note_id) in acc_owned_sessions
        ):
            merged[note_id] = replace(
                status,
                phase=AgentRunPhase.DONE,
                run_started_at=None,
                goal_active=False,
            )
    for note_id, status in published.items():
        local_status = local.get(note_id)
        if local_status is not None and local_status.goal_active:
            status = replace(status, goal_active=True)
        merged[note_id] = status
    return merged
