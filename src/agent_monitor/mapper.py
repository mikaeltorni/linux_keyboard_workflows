"""Map tracker agents and tmux sessions to per-note monitor snapshots."""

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

# Alive runs with no meaningful pane activity longer than this render as DONE
# (or DRAFT when the live text box has typed content). Kept sub-second-class so
# RUNNING → DONE/DRAFT flips on the next monitor cycle rather than multi-second lag.
DEFAULT_IDLE_DONE_THRESHOLD_SECONDS = 0.75

# How long after its tmux session is created a run may still be starting up.
# A terminal paints a shell prompt, the launcher line and the harness splash
# before any run exists; that paint is activity, but not a run, so the phase
# must not read RUNNING (and the badge must not tick a timer) until the pane
# actually shows agent output. Bounded so a genuine run whose pane capture is
# unavailable is only held back for the harness boot window.
DEFAULT_STARTUP_SETTLE_SECONDS = 15.0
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

def parse_iso_timestamp(value: object) -> datetime | None:
    """Parse tracker ISO timestamps into timezone-aware UTC datetimes."""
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
    candidates: list[datetime] = []
    if tmux_last_write_at is not None:
        candidates.append(tmux_last_write_at.astimezone(timezone.utc))
    candidates.extend(
        value
        for value in (
            parse_iso_timestamp(record.get("active_started_at")),
            parse_iso_timestamp(record.get("ended_at")),
            parse_iso_timestamp(record.get("started_at")),
            parse_iso_timestamp(record.get("last_opened_at")),
        )
        if value is not None
    )
    if candidates:
        return max(candidates)
    return now.astimezone(timezone.utc)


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
    return parse_iso_timestamp(record.get("active_started_at"))


def _tmux_last_write_for_agent(
    agent: dict[str, Any],
    *,
    registry: list[dict[str, Any]],
    tmux_by_note: dict[str, str],
    live_tmux: set[str],
    tmux_writes: dict[str, datetime],
) -> datetime | None:
    session = resolve_tmux_session_for_agent(
        agent,
        registry,
        note_tmux=note_tmux_for_agent(agent, tmux_by_note),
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
    session = resolve_tmux_session_for_registry_entry(entry, live_tmux=live_tmux)
    if not session:
        note_tmux = note_tmux_for_registry_entry(entry, tmux_by_note)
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
    note_id = phrase_automation_link_from_agent(agent)[0]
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
    selected, _ambiguous = select_direct_registry_entries_by_note_id(registry)
    return {
        note_id: tmux_name
        for note_id, entry in selected.items()
        if (tmux_name := str(entry.get("tmux_name") or "").strip())
    }


def select_direct_registry_entries_by_note_id(
    registry: list[dict[str, Any]],
    *,
    agents: list[dict[str, Any]] | None = None,
    live_tmux: set[str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[str, ...]]]:
    """Select one stable direct registry identity per Phrase Automation note.

    Duplicate direct note links can remain after a note launches a replacement
    agent. Registry iteration order is not an identity: when duplicates exist,
    the active tracker's shared ``CODEX_AGENT_FEATURE_KEY`` wins. Without that
    exact match, one sole live tmux row is safe; multiple live or inactive rows
    remain ambiguous and are omitted.

    Args:
        registry: Agent Command Center session registry rows.
        agents: Current tracker agent rows used for exact feature-key matching.
        live_tmux: Currently live ``acc-*`` tmux session names.

    Returns:
        ``(selected, ambiguous)`` where ``selected`` maps note ids to one
        registry row and ``ambiguous`` maps unresolved note ids to candidate
        session identifiers for diagnostics.
    """
    live = set(live_tmux or set())
    candidates: dict[str, list[dict[str, Any]]] = {}
    for entry in registry:
        note_id, _notes_file = phrase_automation_link_from_registry(entry)
        if not note_id:
            continue
        if not str(entry.get("id") or entry.get("tmux_name") or "").strip():
            continue
        candidates.setdefault(note_id, []).append(entry)

    agents_by_note: dict[str, list[dict[str, Any]]] = {}
    for agent in agents or []:
        note_id, _notes_file = phrase_automation_link_from_agent(agent)
        if note_id:
            agents_by_note.setdefault(note_id, []).append(agent)

    selected: dict[str, dict[str, Any]] = {}
    ambiguous: dict[str, tuple[str, ...]] = {}
    for note_id, rows in candidates.items():
        if len(rows) == 1:
            selected[note_id] = rows[0]
            continue

        exact_rows: dict[str, dict[str, Any]] = {}
        for agent in agents_by_note.get(note_id, []):
            feature_key = str(agent.get("feature_key") or "").strip()
            kind = str(agent.get("kind") or "").strip()
            if not feature_key:
                continue
            for entry in rows:
                launch_env = entry.get("launch_env") or {}
                if not isinstance(launch_env, dict):
                    continue
                if (
                    str(launch_env.get("CODEX_AGENT_FEATURE_KEY") or "").strip()
                    != feature_key
                ):
                    continue
                if kind and str(entry.get("kind") or "").strip() != kind:
                    continue
                tmux_name = str(entry.get("tmux_name") or "").strip()
                if not bool(agent.get("active_turn")) and tmux_name not in live:
                    continue
                identity = str(entry.get("id") or tmux_name).strip()
                exact_rows[identity] = entry
        if len(exact_rows) == 1:
            selected[note_id] = next(iter(exact_rows.values()))
            continue

        live_rows = [
            entry
            for entry in rows
            if str(entry.get("tmux_name") or "").strip() in live
        ]
        if not exact_rows and len(live_rows) == 1:
            selected[note_id] = live_rows[0]
            continue

        ambiguous[note_id] = tuple(
            sorted(
                str(entry.get("id") or entry.get("tmux_name") or "").strip()
                for entry in rows
            )
        )
    return selected, ambiguous


def _linked_agents_by_note_id(
    agents: list[dict[str, Any]],
    selected_registry: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Return one tracker agent per direct note without relying on row order."""
    candidates: dict[str, list[dict[str, Any]]] = {}
    for agent in agents:
        note_id, _notes_file = phrase_automation_link_from_agent(agent)
        if note_id:
            candidates.setdefault(note_id, []).append(agent)

    selected: dict[str, dict[str, Any]] = {}
    for note_id, rows in candidates.items():
        registry_entry = selected_registry.get(note_id)
        if registry_entry is not None:
            launch_env = registry_entry.get("launch_env") or {}
            feature_key = (
                str(launch_env.get("CODEX_AGENT_FEATURE_KEY") or "").strip()
                if isinstance(launch_env, dict)
                else ""
            )
            kind = str(registry_entry.get("kind") or "").strip()
            exact = [
                agent
                for agent in rows
                if feature_key
                and str(agent.get("feature_key") or "").strip() == feature_key
                and (
                    not kind
                    or str(agent.get("kind") or "").strip() == kind
                )
            ]
            if len(exact) == 1:
                selected[note_id] = exact[0]
                continue
        active = [agent for agent in rows if bool(agent.get("active_turn"))]
        if len(active) == 1:
            selected[note_id] = active[0]
        elif len(rows) == 1:
            selected[note_id] = rows[0]
    return selected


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
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    live_tmux = set(tmux_sessions or [])
    pulse_instants = dict(attention_pulse_at or {})
    attention = set(attention_note_ids or []) | set(pulse_instants)
    registry_rows = list(registry or [])
    handoff_candidates = list(handoff_notes or [])
    pane_writes = dict(tmux_writes or {})
    session_starts = dict(tmux_starts or {})
    captured_panes = dict(pane_texts or {})
    selected_registry, _ambiguous_registry = select_direct_registry_entries_by_note_id(
        registry_rows,
        agents=agents,
        live_tmux=live_tmux,
    )
    tmux_by_note = {
        note_id: tmux_name
        for note_id, entry in selected_registry.items()
        if (tmux_name := str(entry.get("tmux_name") or "").strip())
    }
    handoff_agents = active_handoff_agents_by_note_id(
        agents,
        handoff_candidates,
        tmux_sessions=live_tmux,
        registry_tmux_by_note=tmux_by_note,
    )

    statuses: dict[str, AgentRunStatus] = {}
    seen_note_ids: set[str] = set()
    for note_id, agent in _linked_agents_by_note_id(
        agents, selected_registry
    ).items():
        seen_note_ids.add(note_id)
        pane_write_at = _tmux_last_write_for_agent(
            agent,
            registry=registry_rows,
            tmux_by_note=tmux_by_note,
            live_tmux=live_tmux,
            tmux_writes=pane_writes,
        )
        last_activity = resolve_last_activity_at(
            agent,
            now=reference,
            tmux_last_write_at=pane_write_at,
        )
        run_token = str(agent.get("token") or agent.get("queue_id") or "").strip()
        kind = str(agent.get("kind") or "").strip()
        linked_session = resolve_tmux_session_for_agent(
            agent,
            registry_rows,
            note_tmux=note_tmux_for_agent(agent, tmux_by_note),
            live_tmux=live_tmux,
        )
        phase = _resolve_phase(
            note_id,
            alive=agent_run_is_alive(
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
        statuses[note_id] = AgentRunStatus(
            phase=phase,
            last_activity_at=last_activity,
            run_token=run_token,
            kind=kind,
            run_started_at=resolve_run_started_at(
                agent,
                session=linked_session or "",
                live_tmux=live_tmux,
                tmux_starts=session_starts,
            ),
            goal_active=pane_has_active_goal(
                captured_panes.get(linked_session or "", "")
            ),
        )

    for note_id, entry in selected_registry.items():
        if not note_id or note_id in seen_note_ids:
            continue
        tmux_name = str(entry.get("tmux_name") or "").strip()
        is_live = tmux_name in live_tmux
        seen_note_ids.add(note_id)
        pane_write_at = _tmux_last_write_for_registry_entry(
            entry,
            tmux_by_note=tmux_by_note,
            live_tmux=live_tmux,
            tmux_writes=pane_writes,
        )
        last_activity = resolve_last_activity_at(
            entry,
            now=reference,
            tmux_last_write_at=pane_write_at,
        )
        run_token = str(entry.get("id") or "").strip()
        kind = str(entry.get("kind") or "").strip()
        phase = _resolve_phase(
            note_id,
            alive=is_live,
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
        statuses[note_id] = AgentRunStatus(
            phase=phase,
            last_activity_at=last_activity,
            run_token=run_token,
            kind=kind,
            run_started_at=resolve_run_started_at(
                entry,
                session=tmux_name,
                live_tmux=live_tmux,
                tmux_starts=session_starts,
            ),
            goal_active=pane_has_active_goal(
                captured_panes.get(tmux_name, "")
            ),
        )

    for handoff in handoff_candidates:
        note_id = (handoff.note_id or "").strip()
        if not note_id or not normalize_project_path(handoff.project_path) or note_id in seen_note_ids:
            continue
        agent = handoff_agents.get(note_id)
        if agent is None:
            continue
        seen_note_ids.add(note_id)
        pane_write_at = _tmux_last_write_for_agent(
            agent,
            registry=registry_rows,
            tmux_by_note=tmux_by_note,
            live_tmux=live_tmux,
            tmux_writes=pane_writes,
        )
        last_activity = resolve_last_activity_at(
            agent,
            now=reference,
            tmux_last_write_at=pane_write_at,
        )
        run_token = str(agent.get("token") or agent.get("queue_id") or "").strip()
        kind = str(agent.get("kind") or "").strip()
        linked_session = resolve_tmux_session_for_agent(
            agent,
            registry_rows,
            note_tmux=note_tmux_for_agent(agent, tmux_by_note),
            live_tmux=live_tmux,
        )
        phase = _resolve_phase(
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
        statuses[note_id] = AgentRunStatus(
            phase=phase,
            last_activity_at=last_activity,
            run_token=run_token,
            kind=kind,
            run_started_at=resolve_run_started_at(
                agent,
                session=linked_session or "",
                live_tmux=live_tmux,
                tmux_starts=session_starts,
            ),
            goal_active=pane_has_active_goal(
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
    age = (now - session_started_at.astimezone(timezone.utc)).total_seconds()
    if age < 0 or age > max(float(settle_seconds), 0.0):
        return False
    return not pane_shows_agent_output(pane_text)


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
        return AgentRunPhase.DONE
    blocked = resolve_blocked_run_phase(agent, pane_text=pane_text)
    if blocked is not None:
        return blocked
    if note_id in attention:
        pulse_at = pulse_instants.get(note_id)
        if pulse_at is not None and pane_write_at is not None and pane_write_at > pulse_at:
            pass
        else:
            return AgentRunPhase.ATTN
    idle_seconds = max(
        (now - last_activity_at.astimezone(timezone.utc)).total_seconds(),
        0.0,
    )
    has_draft = live_text_box_has_draft(pane_text)
    box_present = live_text_box_present(pane_text)
    # A window that is still painting its shell/splash has no run to time yet.
    if not has_draft and _run_is_still_starting(
        pane_text, session_started_at=session_started_at, now=now
    ):
        return AgentRunPhase.DONE
    # Fresh genuine activity (real pane writes, not draft typing) stays RUNNING.
    if idle_seconds <= idle_done_threshold_seconds:
        return AgentRunPhase.RUNNING
    # Idle past the short threshold: draft typing is intermediate yellow-green.
    if has_draft:
        return AgentRunPhase.DRAFT
    # Empty live prompt means the agent is waiting on the user.
    if box_present:
        return AgentRunPhase.DONE
    if not active_turn:
        if (
            inactive_done_seconds is not None
            and max(float(inactive_done_seconds), 0.0) <= idle_seconds
        ):
            return AgentRunPhase.DONE
        # Inactive-shell grace with no live prompt (e.g. missing pane capture).
        return AgentRunPhase.RUNNING
    # Active turn, idle, no draft, no live prompt: quiet thinking if we ever saw
    # a write; otherwise never-started idle → DONE.
    if pane_write_at is None:
        return AgentRunPhase.DONE
    return AgentRunPhase.RUNNING


def _best_agent_for_project(
    agents: list[dict[str, Any]],
    *,
    project_key: str,
    tmux_sessions: set[str],
    registry_tmux_by_note: dict[str, str],
) -> dict[str, Any] | None:
    """Return the newest alive tracker agent whose cwd matches ``project_key``."""
    best: dict[str, Any] | None = None
    best_activity: datetime | None = None
    for agent in agents:
        if project_key not in agent_project_paths(agent):
            continue
        if not agent_run_is_alive(
            agent,
            tmux_sessions=tmux_sessions,
            registry_tmux_by_note=registry_tmux_by_note,
        ):
            continue
        activity = resolve_last_activity_at(agent, now=datetime.now(timezone.utc))
        if best is None or best_activity is None or activity > best_activity:
            best = agent
            best_activity = activity
    return best


#: Claim strength when the note's full prompt text is present in the tracker
#: row (a launch-time identifier); beats a project-only correlation.
_CLAIM_EXACT = 2
#: Claim strength when only the project path correlates note and agent.
_CLAIM_PROJECT = 1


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


def _best_agent_for_handoff(
    agents: list[dict[str, Any]],
    *,
    handoff: HandoffNote,
    tmux_sessions: set[str],
    registry_tmux_by_note: dict[str, str],
) -> tuple[dict[str, Any], int] | None:
    """Return the exact active agent for one handoff whenever its prompt matches.

    Multiple agents can run inside the same project. A complete note prompt is
    a stable launch-time identifier in tracker ``command``/``task_description``;
    use it before the legacy project-only fallback. If that fallback is
    ambiguous, return no agent rather than assigning another instance's recent
    pane output to this note.

    Args:
        agents: Tracker agent records.
        handoff: The in-progress note looking for its live run.
        tmux_sessions: Live ``acc-*`` tmux session names.
        registry_tmux_by_note: Direct registry links retained when available.

    Returns:
        ``(agent, strength)`` for the matched run — ``strength`` is
        :data:`_CLAIM_EXACT` for a prompt match and :data:`_CLAIM_PROJECT` for
        the project-only fallback — or ``None`` when nothing matches
        unambiguously.
    """
    project_key = normalize_project_path(handoff.project_path)
    candidates = [
        agent
        for agent in agents
        if project_key in agent_project_paths(agent)
        and agent_run_is_alive(
            agent,
            tmux_sessions=tmux_sessions,
            registry_tmux_by_note=registry_tmux_by_note,
        )
    ]
    text = (handoff.text or "").strip()
    if text:
        exact = [
            agent
            for agent in candidates
            if text
            in "\n".join(
                str(agent.get(field) or "")
                for field in ("command", "task_description")
            )
        ]
        if len(exact) == 1:
            return exact[0], _CLAIM_EXACT
    # A persisted title proves this note already had its own conversation.
    # A sole unrelated agent in the repository cannot replace that identity.
    if len(candidates) == 1 and not handoff.agent_task:
        return candidates[0], _CLAIM_PROJECT
    return None


def handoff_notes_files(handoff_notes: list[HandoffNote]) -> dict[str, str]:
    """Map note id → notes file path for mark-done callbacks."""
    mapping: dict[str, str] = {}
    for handoff in handoff_notes:
        note_id = (handoff.note_id or "").strip()
        notes_file = (handoff.notes_file or "").strip()
        if note_id and notes_file:
            mapping[note_id] = notes_file
    return mapping


def active_project_handoff_tokens(
    agents: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
    *,
    tmux_sessions: set[str],
    registry_tmux_by_note: dict[str, str],
) -> dict[str, str]:
    """Return note id → run token for project-correlated live handoff notes."""
    active: dict[str, str] = {}
    for note_id, agent in active_handoff_agents_by_note_id(
        agents,
        handoff_notes,
        tmux_sessions=tmux_sessions,
        registry_tmux_by_note=registry_tmux_by_note,
    ).items():
        token = str(agent.get("token") or agent.get("queue_id") or "").strip()
        if token:
            active[note_id] = token
    return active


def _resolve_handoff_claims(
    agents: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
    *,
    tmux_sessions: set[str] | list[str],
    registry_tmux_by_note: dict[str, str],
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[str, ...]]]:
    """Resolve note→agent correlation so one live agent backs one note.

    Every note proposes its best correlated agent; the proposals are then
    resolved per agent. Two notes in the same project (duplicated prompts, or
    one prompt plus the project-only fallback) would otherwise both claim the
    single live run and inherit its status, session, and published window title
    — which is how one agent's AI task summary and worktree ended up stored on
    unrelated tasks.

    Args:
        agents: Tracker agent records.
        handoff_notes: Current in-progress note candidates.
        tmux_sessions: Live Agent Command Center tmux session names.
        registry_tmux_by_note: Direct registry links retained when available.

    Returns:
        ``(matched, contested)`` — the unambiguous note id → agent mapping, and
        agent identity → contesting note ids for claims left unassigned.
    """
    live_tmux = set(tmux_sessions)
    claims: dict[str, list[tuple[str, dict[str, Any], int]]] = {}
    for handoff in handoff_notes:
        note_id = (handoff.note_id or "").strip()
        if not note_id or not normalize_project_path(handoff.project_path):
            continue
        claim = _best_agent_for_handoff(
            agents,
            handoff=handoff,
            tmux_sessions=live_tmux,
            registry_tmux_by_note=registry_tmux_by_note,
        )
        if claim is None:
            continue
        agent, strength = claim
        claims.setdefault(_agent_identity(agent), []).append(
            (note_id, agent, strength)
        )

    matched: dict[str, dict[str, Any]] = {}
    contested: dict[str, tuple[str, ...]] = {}
    for identity, note_claims in claims.items():
        best = max(strength for _note_id, _agent, strength in note_claims)
        winners = [
            (note_id, agent)
            for note_id, agent, strength in note_claims
            if strength == best
        ]
        if len(winners) == 1:
            note_id, agent = winners[0]
            matched[note_id] = agent
            continue
        # Ambiguous ownership must stay unassigned: guessing hands one run's
        # pane activity and window title to somebody else's task.
        contested[identity] = tuple(
            note_id for note_id, _agent, _strength in note_claims
        )
    return matched, contested


def active_handoff_agents_by_note_id(
    agents: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
    *,
    tmux_sessions: set[str],
    registry_tmux_by_note: dict[str, str],
) -> dict[str, dict[str, Any]]:
    """Return the unambiguous live tracker agent matched to each handoff note.

    This is the shared reboot-recovery identity path for both status rendering
    and Enter-to-attach session lookup. Exact note text wins; project-only
    correlation is accepted only when a single live agent is a candidate, and
    only when no other note has an equally strong claim on that same agent.

    Args:
        agents: Tracker agent records, including reboot-recovered records that
            may no longer carry a direct phrase-automation note id.
        handoff_notes: Current in-progress note candidates.
        tmux_sessions: Live Agent Command Center tmux session names.
        registry_tmux_by_note: Direct registry links retained when available.

    Returns:
        Note id to matched tracker-agent record for unambiguous live matches.
    """
    matched, _contested = _resolve_handoff_claims(
        agents,
        handoff_notes,
        tmux_sessions=tmux_sessions,
        registry_tmux_by_note=registry_tmux_by_note,
    )
    return matched


def contested_handoff_note_ids(
    agents: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
    *,
    tmux_sessions: set[str] | list[str],
    registry_tmux_by_note: dict[str, str],
) -> dict[str, tuple[str, ...]]:
    """Return the note ids whose shared agent claim was left unassigned.

    :func:`active_handoff_agents_by_note_id` drops these matches by design;
    this companion exposes them so the caller can log the ambiguity instead of
    leaving an invisible "my agent status vanished" gap.

    Args:
        agents: Tracker agent records.
        handoff_notes: Current in-progress note candidates.
        tmux_sessions: Live Agent Command Center tmux session names.
        registry_tmux_by_note: Direct registry links retained when available.

    Returns:
        Agent identity key → the note ids that contested it. Empty when every
        claim resolved to a single owner.
    """
    _matched, contested = _resolve_handoff_claims(
        agents,
        handoff_notes,
        tmux_sessions=tmux_sessions,
        registry_tmux_by_note=registry_tmux_by_note,
    )
    return contested


def attachable_registry_entries_by_note_id(
    registry: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
) -> dict[str, dict[str, Any]]:
    """Match pre-link ACC bookmarks to notes by exact prompt and project.

    Registry rows created before Phrase Automation link fields were persisted
    can outlive both tracker state and tmux panes across a reboot. A row is
    attachable only when its stored launch command contains one note's exact
    text, its project matches, and the match is one-to-one in both directions.

    Args:
        registry: Persisted Agent Command Center session rows.
        handoff_notes: Current in-progress notes with project paths and text.

    Returns:
        Note id to unambiguously matched registry row. Directly linked rows are
        excluded because their stable note ids take priority at the caller.
    """
    candidates_by_note: dict[str, list[dict[str, Any]]] = {}
    for handoff in handoff_notes:
        note_id = (handoff.note_id or "").strip()
        project_key = normalize_project_path(handoff.project_path)
        text = (handoff.text or "").strip()
        if not note_id or not project_key or not text:
            continue
        matches: list[dict[str, Any]] = []
        for entry in registry:
            direct_note_id, _notes_file = phrase_automation_link_from_registry(entry)
            if direct_note_id or project_key not in registry_project_paths(entry):
                continue
            command = entry.get("launch_command") or []
            if not isinstance(command, list):
                continue
            command_text = "\n".join(str(part) for part in command)
            if text in command_text and str(entry.get("id") or "").strip():
                matches.append(entry)
        if matches:
            candidates_by_note[note_id] = matches

    unique_entries: dict[str, int] = {}
    for matches in candidates_by_note.values():
        if len(matches) == 1:
            entry_id = str(matches[0].get("id") or "").strip()
            unique_entries[entry_id] = unique_entries.get(entry_id, 0) + 1

    matched: dict[str, dict[str, Any]] = {}
    for note_id, matches in candidates_by_note.items():
        if len(matches) != 1:
            continue
        entry = matches[0]
        entry_id = str(entry.get("id") or "").strip()
        if unique_entries.get(entry_id) == 1:
            matched[note_id] = entry
    return matched


def titled_registry_entries_by_note_id(
    registry: list[dict[str, Any]],
    handoff_notes: list[HandoffNote],
) -> dict[str, dict[str, Any]]:
    """Recover opening links displaced onto an untitled duplicate note.

    A saved title is corroborating evidence, never an identity on its own.
    Require the same project, full launch prompt, and ACC summary, and reject
    collisions in either direction. A linked row can be shared for opening
    only when its current owner is an untitled copy of the same task (or no
    longer in progress). Neither the registry nor the notes document is edited.

    Args:
        registry: Persisted ACC session records, including inactive bookmarks.
        handoff_notes: Current notes with their previously published titles.

    Returns:
        Unambiguous note-to-session opening aliases. Callers must retain direct
        identities and must not synchronize metadata through these aliases.
    """
    # notes.__init__ loads workspace_runtime, which imports this mapper. Keep
    # the shared title parser lazy so a fresh monitor import is cycle-free.
    from ..notes.agent_title import split_acc_title

    notes_by_id = {note.note_id: note for note in handoff_notes}
    candidates: dict[str, list[dict[str, Any]]] = {}
    for note in handoff_notes:
        title = split_acc_title(note.agent_task)
        text = note.text.strip()
        project = normalize_project_path(note.project_path)
        if not title or not text or not project:
            continue
        for entry in registry:
            if not entry.get("id") or title[0] != str(entry.get("summary") or "").strip():
                continue
            if project not in registry_project_paths(entry):
                continue
            command = entry.get("launch_command")
            if not isinstance(command, list):
                continue
            # Match an entire prompt argument, optionally followed by the
            # launcher's instructions. Mentioning a task inside another prompt
            # or matching a few words is not proof of conversation ownership.
            prompts = [str(part).strip().removeprefix("/goal ") for part in command]
            if not any(
                prompt == text or prompt.startswith(text + "\n\n")
                for prompt in prompts
            ):
                continue
            owner_id, notes_file = phrase_automation_link_from_registry(entry)
            if owner_id:
                if owner_id == note.note_id:
                    continue
                if normalize_project_path(notes_file) != normalize_project_path(
                    note.notes_file
                ):
                    continue
                owner = notes_by_id.get(owner_id)
                if owner is not None and (
                    owner.text.strip() != text
                    or normalize_project_path(owner.project_path) != project
                    or owner.agent_task.strip()
                ):
                    continue
            candidates.setdefault(note.note_id, []).append(entry)

    # Count all claims, including notes with multiple candidates: a competing
    # ambiguous claim must not make another note's match appear unique.
    claimants: dict[str, set[str]] = {}
    for note_id, entries in candidates.items():
        for entry in entries:
            claimants.setdefault(str(entry["id"]), set()).add(note_id)
    return {
        note_id: entries[0]
        for note_id, entries in candidates.items()
        if len(entries) == 1 and len(claimants[str(entries[0]["id"])]) == 1
    }
