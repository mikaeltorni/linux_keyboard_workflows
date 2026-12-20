"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/mapper.py (SRP split): timestamps.

The facade mapper.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from .handoff_notes import (
    HandoffNote,
    agent_project_paths,
    normalize_project_path,
    registry_project_paths,
)
from .stale_pane import (
    live_text_box_has_draft,
    live_text_box_present,
    pane_has_active_goal,
    pane_shows_agent_output,
    resolve_blocked_run_phase,
)
from .status import AgentRunPhase, AgentRunStatus
from .tmux_activity import (
    note_tmux_for_agent,
    note_tmux_for_registry_entry,
    resolve_tmux_session_for_agent,
    resolve_tmux_session_for_registry_entry,
)
from .tracker_state import (
    phrase_automation_link_from_agent,
    phrase_automation_link_from_registry,
)

import importlib as _importlib


def _facade():
    """Return the facade module agent_monitor.mapper (lazy import avoids a cycle).

    Parameters: none.
    Returns: the agent_monitor.mapper module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'mapper')


def parse_iso_timestamp(value: object) -> datetime | None:
    """Parse tracker ISO timestamps into timezone-aware UTC datetimes."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = _facade().datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_facade().timezone.utc)
    return parsed.astimezone(_facade().timezone.utc)

def resolve_last_activity_at(
    record: dict[str, Any],
    *,
    now: datetime,
    tmux_last_write_at: datetime | None = None,
) -> datetime:
    """Pick the newest activity timestamp for elapsed-time rendering.

    When a linked tmux pane write has been observed, that instant wins over
    tracker metadata such as ``active_started_at``.
    """
    candidates: list[_facade().datetime] = []
    if tmux_last_write_at is not None:
        candidates.append(tmux_last_write_at.astimezone(_facade().timezone.utc))
    candidates.extend(
        value
        for value in (
            _facade().parse_iso_timestamp(record.get("active_started_at")),
            _facade().parse_iso_timestamp(record.get("ended_at")),
            _facade().parse_iso_timestamp(record.get("started_at")),
            _facade().parse_iso_timestamp(record.get("last_opened_at")),
        )
        if value is not None
    )
    if candidates:
        return max(candidates)
    return now.astimezone(_facade().timezone.utc)

def resolve_run_started_at(
    record: dict[str, Any],
    *,
    session: str,
    live_tmux: set[str],
    tmux_starts: dict[str, datetime],
) -> datetime | None:
    """Return the tracked turn start for a live run, or ``None``.

    ACC times a run from ``active_started_at`` while ``active_turn`` is true.
    A process or tmux creation instant describes the terminal, not the current
    turn, and must never start a fallback clock in the notes row. ACC's
    published snapshot supplies its observed ``working_since`` for untracked
    turns when available.

    Args:
        record: Tracker agent row or ACC registry entry for the note.
        session: Linked tmux session name ("" when none was resolved).
        live_tmux: Currently live ``acc-*`` session names.
        tmux_starts: Retained for the existing mapper call surface; session
            creation is still used by startup detection, not this timer.

    Returns:
        UTC start instant for a tracked live turn, else ``None``.
    """
    if not session or session not in live_tmux:
        return None
    if not bool(record.get("active_turn")):
        return None
    return _facade().parse_iso_timestamp(record.get("active_started_at"))

def _tmux_last_write_for_agent(
    agent: dict[str, Any],
    *,
    registry: list[dict[str, Any]],
    tmux_by_note: dict[str, str],
    live_tmux: set[str],
    tmux_writes: dict[str, datetime],
) -> datetime | None:
    session = _facade().resolve_tmux_session_for_agent(
        agent,
        registry,
        note_tmux=_facade().note_tmux_for_agent(agent, tmux_by_note),
        live_tmux=live_tmux,
    )
    if not session:
        return None
    return tmux_writes.get(session)

def _tmux_last_write_for_registry_entry(
    entry: dict[str, Any],
    *,
    tmux_by_note: dict[str, str],
    live_tmux: set[str],
    tmux_writes: dict[str, datetime],
) -> datetime | None:
    session = _facade().resolve_tmux_session_for_registry_entry(entry, live_tmux=live_tmux)
    if not session:
        note_tmux = _facade().note_tmux_for_registry_entry(entry, tmux_by_note)
        if note_tmux in live_tmux:
            session = note_tmux
    if not session:
        return None
    return tmux_writes.get(session)

def agent_run_is_alive(
    agent: dict[str, Any],
    *,
    tmux_sessions: set[str],
    registry_tmux_by_note: dict[str, str],
) -> bool:
    """Return whether a linked agent still has a live turn or tmux session."""
    if bool(agent.get("active_turn")):
        return True
    direct_tmux = str(agent.get("tmux_name") or "").strip()
    if direct_tmux and direct_tmux in tmux_sessions:
        return True
    note_id = _facade().phrase_automation_link_from_agent(agent)[0]
    tmux_name = registry_tmux_by_note.get(note_id, "")
    if tmux_name and tmux_name in tmux_sessions:
        return True
    token = str(agent.get("token") or "").strip()
    kind = str(agent.get("kind") or "").strip()
    if token and kind:
        slug = "".join(ch for ch in token if ch.isalnum())[:12] or "session"
        guessed = f"acc-{kind}-{slug}"
        if guessed in tmux_sessions:
            return True
    return False

def build_registry_tmux_by_note_id(registry: list[dict[str, Any]]) -> dict[str, str]:
    """Map unambiguous handoff note ids to wrapped ``acc-*`` tmux sessions."""
    selected, _ambiguous = _facade().select_direct_registry_entries_by_note_id(registry)
    return {
        note_id: tmux_name
        for note_id, entry in selected.items()
        if (tmux_name := str(entry.get("tmux_name") or "").strip())
    }

