"""Attention pulse side-channel read by the tmux-backed monitor prototype."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_ATTENTION_TTL_SECONDS = 120.0
PULSES_FILENAME = "attention_pulses.json"
# Pulses older than this are dropped on every write so neither the on-disk
# store nor the in-memory mirror grows without bound across long sessions.
PULSE_RETENTION_SECONDS = 3600.0

_in_memory_pulses: list[dict[str, str]] = []
_in_memory_lock = threading.Lock()


def default_pulses_path(state_dir: Path | None = None) -> Path:
    """Return the tracker-state attention pulse file path."""
    base = state_dir or (Path.home() / ".local/state/codex-agent-tracker")
    return base / PULSES_FILENAME


def record_attention_pulse(
    note_id: str,
    *,
    at: datetime | None = None,
    run_token: str = "",
    pulses_path: Path | None = None,
) -> None:
    """Append one attention pulse for ``note_id`` (prototype hook side-channel).

    Args:
        note_id: Linked in-progress note id from the handoff env.
        at: Pulse timestamp; defaults to UTC now.
        run_token: Optional tracker token for dedupe across concurrent runs.
        pulses_path: Optional on-disk store; also mirrors into in-memory TTL.
    """
    normalized_id = (note_id or "").strip()
    if not normalized_id:
        return
    instant = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    entry = {
        "note_id": normalized_id,
        "at": instant.isoformat(),
        "run_token": (run_token or "").strip(),
    }
    retention_cutoff = instant.timestamp() - PULSE_RETENTION_SECONDS
    with _in_memory_lock:
        _in_memory_pulses.append(entry)
        _in_memory_pulses[:] = _prune_pulses(_in_memory_pulses, retention_cutoff)
    path = pulses_path or default_pulses_path()
    try:
        existing = _read_pulse_file(path)
        existing.append(entry)
        pruned = _prune_pulses(existing, retention_cutoff)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"pulses": pruned}, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def _prune_pulses(
    pulses: list[dict[str, Any]], retention_cutoff: float
) -> list[dict[str, str]]:
    """Drop malformed pulses and those older than the retention cutoff."""
    kept: list[dict[str, str]] = []
    for entry in pulses:
        at = _parse_iso(entry.get("at"))
        if at is None or at.timestamp() < retention_cutoff:
            continue
        kept.append(entry)
    return kept


def active_attention_note_ids(
    *,
    now: datetime | None = None,
    ttl_seconds: float = DEFAULT_ATTENTION_TTL_SECONDS,
    pulses_path: Path | None = None,
) -> set[str]:
    """Return note ids with a recent attention pulse inside ``ttl_seconds``.

    Args:
        now: Reference clock; defaults to UTC now.
        ttl_seconds: How long an attention pulse keeps ``ATTN`` visible.
        pulses_path: Optional on-disk pulse file under tracker state.

    Returns:
        Note ids that should render the attention prefix state.
    """
    return set(
        latest_attention_pulse_at(
            now=now, ttl_seconds=ttl_seconds, pulses_path=pulses_path
        )
    )


def latest_attention_pulse_at(
    *,
    now: datetime | None = None,
    ttl_seconds: float = DEFAULT_ATTENTION_TTL_SECONDS,
    pulses_path: Path | None = None,
) -> dict[str, datetime]:
    """Return the newest in-TTL pulse instant per note id.

    The mapper compares these against live tmux pane writes so a run that
    resumed after its clarification is answered flips back from ``ATTN`` to
    ``RUNNING`` instead of sticking for the whole TTL.

    Args:
        now: Reference clock; defaults to UTC now.
        ttl_seconds: How long an attention pulse keeps ``ATTN`` visible.
        pulses_path: Optional on-disk pulse file under tracker state.

    Returns:
        Mapping of note id → most recent pulse instant within ``ttl_seconds``.
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    cutoff = reference.timestamp() - max(float(ttl_seconds), 0.0)
    latest: dict[str, datetime] = {}
    for entry in _collect_pulses(pulses_path):
        note_id = (entry.get("note_id") or "").strip()
        at = _parse_iso(entry.get("at"))
        if not note_id or at is None or at.timestamp() < cutoff:
            continue
        current = latest.get(note_id)
        if current is None or at > current:
            latest[note_id] = at
    return latest


def _collect_pulses(pulses_path: Path | None) -> list[dict[str, Any]]:
    with _in_memory_lock:
        rows = list(_in_memory_pulses)
    rows.extend(_read_pulse_file(pulses_path or default_pulses_path()))
    return rows


def _read_pulse_file(path: Path) -> list[dict[str, Any]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    pulses = raw.get("pulses") if isinstance(raw, dict) else None
    if not isinstance(pulses, list):
        return []
    return [item for item in pulses if isinstance(item, dict)]


def _parse_iso(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def clear_in_memory_pulses_for_tests() -> None:
    """Reset the in-memory pulse buffer (test helper)."""
    with _in_memory_lock:
        _in_memory_pulses.clear()