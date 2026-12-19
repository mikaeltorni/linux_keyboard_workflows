"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/mapper.py (SRP split): handoff.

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
    project_key = _facade().normalize_project_path(handoff.project_path)
    candidates = [
        agent
        for agent in agents
        if project_key in _facade().agent_project_paths(agent)
        and _facade().agent_run_is_alive(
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
            return exact[0], _facade()._CLAIM_EXACT
    # A persisted title proves this note already had its own conversation.
    # A sole unrelated agent in the repository cannot replace that identity.
    if len(candidates) == 1 and not handoff.agent_task:
        return candidates[0], _facade()._CLAIM_PROJECT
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
    for note_id, agent in _facade().active_handoff_agents_by_note_id(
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
    claims: dict[str, list[tuple[str, dict[str, _facade().Any], int]]] = {}
    for handoff in handoff_notes:
        note_id = (handoff.note_id or "").strip()
        if not note_id or not _facade().normalize_project_path(handoff.project_path):
            continue
        claim = _facade()._best_agent_for_handoff(
            agents,
            handoff=handoff,
            tmux_sessions=live_tmux,
            registry_tmux_by_note=registry_tmux_by_note,
        )
        if claim is None:
            continue
        agent, strength = claim
        claims.setdefault(_facade()._agent_identity(agent), []).append(
            (note_id, agent, strength)
        )

    matched: dict[str, dict[str, _facade().Any]] = {}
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
    matched, _contested = _facade()._resolve_handoff_claims(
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
    _matched, contested = _facade()._resolve_handoff_claims(
        agents,
        handoff_notes,
        tmux_sessions=tmux_sessions,
        registry_tmux_by_note=registry_tmux_by_note,
    )
    return contested

