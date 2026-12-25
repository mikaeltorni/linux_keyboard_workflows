"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/mapper.py (SRP split): mapping.

The facade mapper.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import sys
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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "mapper")

from .mapper_config import DEFAULT_IDLE_DONE_THRESHOLD_SECONDS, DEFAULT_STARTUP_SETTLE_SECONDS


_ENDED_SESSION_FIELDS = (
    "id", "kind", "active_started_at", "ended_at", "started_at", "last_opened_at",
)


@lru_cache(maxsize=8192)
def _ended_session_status(run_token: str, kind: str, *times: str) -> AgentRunStatus | None:
    """Describe a session whose terminal is gone, which can no longer change.

    Most registry rows are such sessions, and each poll meets all of them.

    Parameters: run_token - session id; kind - agent program; times - recorded activity times.
    Returns: finished status, or None without a usable time.
    """
    print(f"run_token={run_token} kind={kind} times={times}", file=sys.stderr)
    known = [moment for moment in map(_facade().parse_iso_timestamp, times) if moment is not None]
    result = AgentRunStatus(
        phase=AgentRunPhase.DONE, last_activity_at=max(known), run_token=run_token, kind=kind,
    ) if known else None
    print(f"result={result}", file=sys.stderr)
    return result


def map_tracker_agents_to_note_statuses(
    agents: list[dict[str, Any]],
    *,
    tmux_sessions: list[str] | set[str] | None = None,
    attention_note_ids: set[str] | None = None,
    attention_pulse_at: dict[str, datetime] | None = None,
    registry: list[dict[str, Any]] | None = None,
    handoff_notes: list[HandoffNote] | None = None,
    tmux_writes: dict[str, datetime] | None = None,
    tmux_starts: dict[str, datetime] | None = None,
    pane_texts: dict[str, str] | None = None,
    inactive_done_seconds: float | None = None,
    now: datetime | None = None,
    idle_done_threshold_seconds: float = DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
) -> dict[str, AgentRunStatus]:
    """Derive per-note monitor snapshots from tracker agents and tmux state.

    Args:
        agents: Tracker ``state.json`` agent dicts (may include non-linked rows).
        tmux_sessions: Live ``acc-*`` tmux session names from the host.
        attention_note_ids: Note ids with a recent attention pulse (legacy;
            treated as always-attention while alive when no instant is known).
        attention_pulse_at: Newest pulse instant per note id. When the linked
            pane has written *after* this instant the run renders ``RUNNING``
            again instead of holding ``ATTN`` for the full pulse TTL.
        registry: Optional ACC session registry rows for tmux fallback correlation.
        handoff_notes: In-progress notes used for project-path fallback when tracker
            rows lack ``phrase_automation_note_id`` (common when the agent was
            launched before promotion or outside the handoff env).
        tmux_writes: Last pane-write instants keyed by live ``acc-*`` session name.
        tmux_starts: Session creation instants keyed by live ``acc-*`` session
            name, used to classify a newly opened shell during startup.
        pane_texts: Optional raw pane captures keyed by session name for STOPPED
            fallback when ACC has not yet published ``run_phase``.
        inactive_done_seconds: Grace interval after which a live tmux shell
            with no active tracker turn and no pane activity renders ``DONE``.
            ``None`` disables this inference. Persisted registry links whose
            tmux session is absent render ``DONE`` immediately.
        now: Reference clock; defaults to UTC now.
        idle_done_threshold_seconds: Alive runs idle longer than this render DONE.

    Returns:
        Mapping of in-progress note id → :class:`AgentRunStatus`. Tracker- or
        registry-linked runs that are no longer alive are reported as ``DONE``
        rather than omitted, so their status survives process and OS restarts.
    """
    reference = now or _facade().datetime.now(_facade().timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=_facade().timezone.utc)
    live_tmux = set(tmux_sessions or [])
    pulse_instants = dict(attention_pulse_at or {})
    attention = set(attention_note_ids or []) | set(pulse_instants)
    registry_rows = list(registry or [])
    handoff_candidates = list(handoff_notes or [])
    pane_writes = dict(tmux_writes or {})
    session_starts = dict(tmux_starts or {})
    captured_panes = dict(pane_texts or {})
    selected_registry, _ambiguous_registry = _facade().select_direct_registry_entries_by_note_id(
        registry_rows,
        agents=agents,
        live_tmux=live_tmux,
    )
    tmux_by_note = {
        note_id: tmux_name
        for note_id, entry in selected_registry.items()
        if (tmux_name := str(entry.get("tmux_name") or "").strip())
    }
    handoff_agents = _facade().active_handoff_agents_by_note_id(
        agents,
        handoff_candidates,
        tmux_sessions=live_tmux,
        registry_tmux_by_note=tmux_by_note,
    )

    statuses: dict[str, _facade().AgentRunStatus] = {}
    # An agent can only resolve to a live session, so ended rows cannot matter.
    live_rows = [
        row for row in registry_rows if str(row.get("tmux_name") or "").strip() in live_tmux
    ]
    seen_note_ids: set[str] = set()
    for note_id, agent in _facade()._linked_agents_by_note_id(
        agents, selected_registry
    ).items():
        seen_note_ids.add(note_id)
        pane_write_at = _facade()._tmux_last_write_for_agent(
            agent,
            registry=live_rows,
            tmux_by_note=tmux_by_note,
            live_tmux=live_tmux,
            tmux_writes=pane_writes,
        )
        last_activity = _facade().resolve_last_activity_at(
            agent,
            now=reference,
            tmux_last_write_at=pane_write_at,
        )
        run_token = str(agent.get("token") or agent.get("queue_id") or "").strip()
        kind = str(agent.get("kind") or "").strip()
        linked_session = _facade().resolve_tmux_session_for_agent(
            agent,
            live_rows,
            note_tmux=_facade().note_tmux_for_agent(agent, tmux_by_note),
            live_tmux=live_tmux,
        )
        phase = _facade()._resolve_phase(
            note_id,
            alive=_facade().agent_run_is_alive(
                agent, tmux_sessions=live_tmux, registry_tmux_by_note=tmux_by_note
            ),
            attention=attention,
            pulse_instants=pulse_instants,
            last_activity_at=last_activity,
            pane_write_at=pane_write_at,
            now=reference,
            active_turn=bool(agent.get("active_turn")),
            agent=agent,
            pane_text=captured_panes.get(linked_session or "", ""),
            session_started_at=session_starts.get(linked_session or ""),
            inactive_done_seconds=inactive_done_seconds,
            idle_done_threshold_seconds=idle_done_threshold_seconds,
        )
        statuses[note_id] = _facade().AgentRunStatus(
            phase=phase,
            last_activity_at=last_activity,
            run_token=run_token,
            kind=kind,
            run_started_at=_facade().resolve_run_started_at(
                agent,
                session=linked_session or "",
                live_tmux=live_tmux,
                tmux_starts=session_starts,
            ),
            goal_active=_facade().pane_has_active_goal(
                captured_panes.get(linked_session or "", "")
            ),
        )

    for note_id, entry in selected_registry.items():
        if not note_id or note_id in seen_note_ids:
            continue
        tmux_name = str(entry.get("tmux_name") or "").strip()
        seen_note_ids.add(note_id)
        if tmux_name not in live_tmux:
            ended = _ended_session_status(
                *(str(entry.get(field) or "").strip() for field in _ENDED_SESSION_FIELDS)
            )
            statuses[note_id] = ended or AgentRunStatus(
                phase=AgentRunPhase.DONE,
                last_activity_at=reference.astimezone(timezone.utc),
                run_token=str(entry.get("id") or "").strip(),
                kind=str(entry.get("kind") or "").strip(),
            )
            continue
        pane_write_at = _facade()._tmux_last_write_for_registry_entry(
            entry,
            tmux_by_note=tmux_by_note,
            live_tmux=live_tmux,
            tmux_writes=pane_writes,
        )
        last_activity = _facade().resolve_last_activity_at(
            entry,
            now=reference,
            tmux_last_write_at=pane_write_at,
        )
        run_token = str(entry.get("id") or "").strip()
        kind = str(entry.get("kind") or "").strip()
        phase = _facade()._resolve_phase(
            note_id,
            alive=True,
            attention=attention,
            pulse_instants=pulse_instants,
            last_activity_at=last_activity,
            pane_write_at=pane_write_at,
            now=reference,
            active_turn=False,
            agent=entry,
            pane_text=captured_panes.get(tmux_name, ""),
            session_started_at=session_starts.get(tmux_name),
            inactive_done_seconds=inactive_done_seconds,
            idle_done_threshold_seconds=idle_done_threshold_seconds,
        )
        statuses[note_id] = _facade().AgentRunStatus(
            phase=phase,
            last_activity_at=last_activity,
            run_token=run_token,
            kind=kind,
            run_started_at=_facade().resolve_run_started_at(
                entry,
                session=tmux_name,
                live_tmux=live_tmux,
                tmux_starts=session_starts,
            ),
            goal_active=_facade().pane_has_active_goal(
                captured_panes.get(tmux_name, "")
            ),
        )

    for handoff in handoff_candidates:
        note_id = (handoff.note_id or "").strip()
        if not note_id or not _facade().normalize_project_path(handoff.project_path) or note_id in seen_note_ids:
            continue
        agent = handoff_agents.get(note_id)
        if agent is None:
            continue
        seen_note_ids.add(note_id)
        pane_write_at = _facade()._tmux_last_write_for_agent(
            agent,
            registry=live_rows,
            tmux_by_note=tmux_by_note,
            live_tmux=live_tmux,
            tmux_writes=pane_writes,
        )
        last_activity = _facade().resolve_last_activity_at(
            agent,
            now=reference,
            tmux_last_write_at=pane_write_at,
        )
        run_token = str(agent.get("token") or agent.get("queue_id") or "").strip()
        kind = str(agent.get("kind") or "").strip()
        linked_session = _facade().resolve_tmux_session_for_agent(
            agent,
            live_rows,
            note_tmux=_facade().note_tmux_for_agent(agent, tmux_by_note),
            live_tmux=live_tmux,
        )
        phase = _facade()._resolve_phase(
            note_id,
            alive=True,
            attention=attention,
            pulse_instants=pulse_instants,
            last_activity_at=last_activity,
            pane_write_at=pane_write_at,
            now=reference,
            active_turn=bool(agent.get("active_turn")),
            agent=agent,
            pane_text=captured_panes.get(linked_session or "", ""),
            session_started_at=session_starts.get(linked_session or ""),
            inactive_done_seconds=inactive_done_seconds,
            idle_done_threshold_seconds=idle_done_threshold_seconds,
        )
        statuses[note_id] = _facade().AgentRunStatus(
            phase=phase,
            last_activity_at=last_activity,
            run_token=run_token,
            kind=kind,
            run_started_at=_facade().resolve_run_started_at(
                agent,
                session=linked_session or "",
                live_tmux=live_tmux,
                tmux_starts=session_starts,
            ),
            goal_active=_facade().pane_has_active_goal(
                captured_panes.get(linked_session or "", "")
            ),
        )
    return statuses

def _run_is_still_starting(
    pane_text: str,
    *,
    session_started_at: datetime | None,
    now: datetime,
    settle_seconds: float = DEFAULT_STARTUP_SETTLE_SECONDS,
) -> bool:
    """Return whether the run's window is still booting rather than running.

    True only while the tmux session is younger than ``settle_seconds`` *and*
    the pane shows no agent output — so a run that starts producing output
    immediately is never held back, and an established run that merely lost
    its pane capture (old session) keeps its inactive-shell grace.

    Args:
        pane_text: Live pane capture for the run's session ("" when missing).
        session_started_at: Creation instant of the linked tmux session.
        now: Reference clock.
        settle_seconds: Harness boot window measured from session creation.

    Returns:
        ``True`` when the window is still starting up.
    """
    if session_started_at is None:
        return False
    age = (now - session_started_at.astimezone(_facade().timezone.utc)).total_seconds()
    if age < 0 or age > max(float(settle_seconds), 0.0):
        return False
    return not _facade().pane_shows_agent_output(pane_text)

def _resolve_phase(
    note_id: str,
    *,
    alive: bool,
    attention: set[str],
    pulse_instants: dict[str, datetime],
    last_activity_at: datetime,
    pane_write_at: datetime | None,
    now: datetime,
    active_turn: bool,
    agent: dict[str, Any],
    pane_text: str = "",
    session_started_at: datetime | None = None,
    inactive_done_seconds: float | None = None,
    idle_done_threshold_seconds: float = DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
) -> AgentRunPhase:
    """Pick the browse-row phase for one linked run.

    Precedence: dead runs are ``DONE``; ACC-published or pane-matched
    ``INTERRUPTED``/``STOPPED`` blocks win next; unanswered attention pulses are
    ``ATTN``; then *fresh* genuine activity (within
    ``idle_done_threshold_seconds`` of ``last_activity_at``) is ``RUNNING``.
    Past that idle window: non-empty text-box draft → ``DRAFT``; empty live
    prompt → ``DONE``; mid-turn with no prompt may stay ``RUNNING`` while
    ``active_turn`` and a prior pane write exist (quiet thinking); ended turns
    fall to ``DONE`` after ``inactive_done_seconds``. Stale pane writes alone
    never keep a draft-typing session on full ``RUNNING`` yellow.

    Args:
        note_id: In-progress note id for the run.
        alive: Whether the run has a live turn or backing tmux session.
        attention: All note ids with an in-TTL pulse (id-only or timed).
        pulse_instants: Newest pulse instant per note id, when known.
        last_activity_at: Newest tracker or pane activity instant.
        pane_write_at: Last observed tmux pane write, if any.
        now: Reference clock for idle rollover.
        active_turn: Whether tracker state still reports an active model turn.
        agent: Tracker agent or registry row carrying ACC ``run_phase``.
        pane_text: Optional live pane capture for STOPPED fallback and draft
            text-box detection.
        session_started_at: Creation instant of the linked tmux session, used
            to spot a window that is still starting up.
        inactive_done_seconds: Inactive-shell grace interval, or ``None``.
        idle_done_threshold_seconds: Seconds without activity before short idle DONE.

    Returns:
        Phase to render for the run's browse row.
    """
    if not alive:
        return _facade().AgentRunPhase.DONE
    blocked = _facade().resolve_blocked_run_phase(agent, pane_text=pane_text)
    if blocked is not None:
        return blocked
    if note_id in attention:
        pulse_at = pulse_instants.get(note_id)
        if pulse_at is not None and pane_write_at is not None and pane_write_at > pulse_at:
            pass
        else:
            return _facade().AgentRunPhase.ATTN
    idle_seconds = max(
        (now - last_activity_at.astimezone(_facade().timezone.utc)).total_seconds(),
        0.0,
    )
    has_draft = _facade().live_text_box_has_draft(pane_text)
    box_present = _facade().live_text_box_present(pane_text)
    # A window that is still painting its shell/splash has no run to time yet.
    if not has_draft and _facade()._run_is_still_starting(
        pane_text, session_started_at=session_started_at, now=now
    ):
        return _facade().AgentRunPhase.DONE
    # Fresh genuine activity (real pane writes, not draft typing) stays RUNNING.
    if idle_seconds <= idle_done_threshold_seconds:
        return _facade().AgentRunPhase.RUNNING
    # Idle past the short threshold: draft typing is intermediate yellow-green.
    if has_draft:
        return _facade().AgentRunPhase.DRAFT
    # Empty live prompt means the agent is waiting on the user.
    if box_present:
        return _facade().AgentRunPhase.DONE
    if not active_turn:
        if (
            inactive_done_seconds is not None
            and max(float(inactive_done_seconds), 0.0) <= idle_seconds
        ):
            return _facade().AgentRunPhase.DONE
        # Inactive-shell grace with no live prompt (e.g. missing pane capture).
        return _facade().AgentRunPhase.RUNNING
    # Active turn, idle, no draft, no live prompt: quiet thinking if we ever saw
    # a write; otherwise never-started idle → DONE.
    if pane_write_at is None:
        return _facade().AgentRunPhase.DONE
    return _facade().AgentRunPhase.RUNNING

def _best_agent_for_project(
    agents: list[dict[str, Any]],
    *,
    project_key: str,
    tmux_sessions: set[str],
    registry_tmux_by_note: dict[str, str],
) -> dict[str, Any] | None:
    """Return the newest alive tracker agent whose cwd matches ``project_key``."""
    best: dict[str, _facade().Any] | None = None
    best_activity: _facade().datetime | None = None
    for agent in agents:
        if project_key not in _facade().agent_project_paths(agent):
            continue
        if not _facade().agent_run_is_alive(
            agent,
            tmux_sessions=tmux_sessions,
            registry_tmux_by_note=registry_tmux_by_note,
        ):
            continue
        activity = _facade().resolve_last_activity_at(agent, now=_facade().datetime.now(_facade().timezone.utc))
        if best is None or best_activity is None or activity > best_activity:
            best = agent
            best_activity = activity
    return best

def _agent_identity(agent: dict[str, Any]) -> str:
    """Return a stable key identifying one tracker agent row.

    Correlated matches must be checked for collisions *between* notes, which
    needs a hashable identity for an otherwise unhashable dict. Launch-time
    identifiers are preferred so two snapshots of the same run compare equal;
    object identity is the last resort.

    Args:
        agent: Tracker agent record.

    Returns:
        A non-empty key unique to that agent run.
    """
    for field in ("token", "queue_id", "feature_key"):
        value = str(agent.get(field) or "").strip()
        if value:
            return f"{field}:{value}"
    return f"object:{id(agent):x}"

