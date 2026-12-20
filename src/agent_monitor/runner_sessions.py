"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/runner.py (SRP split): sessions.

The facade runner.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from dataclasses import replace
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from ..base_component import BaseComponent
from ..code_review.models import ReviewSession
from ..code_review.sessions import build_review_sessions
from ..code_review.worktree_resolver import ReviewWorktreeResolver
from .attention_log_watcher import NotifyLogTailState, ingest_attention_from_notify_logs
from .attention_pulses import default_pulses_path, latest_attention_pulse_at
from .auto_shutdown import AutoShutdownController
from .handoff_notes import HandoffNote
from .mapper import (
    DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    active_handoff_agents_by_note_id,
    attachable_registry_entries_by_note_id,
    contested_handoff_note_ids,
    map_tracker_agents_to_note_statuses,
    select_direct_registry_entries_by_note_id,
    titled_registry_entries_by_note_id,
)
from .model_probe import (
    ObservedAgentModel,
    observe_agent_model,
    session_kind_from_tmux_name,
)
from .phase_memory import PhaseMemory
from .terminal_recovery import TerminalRecovery
from .published_status import (
    edited_worktrees, load_published_note_statuses, merge_published_statuses,
    published_snapshot_path, read_published_snapshot, snapshot_is_fresh,
)
from .stale_pane import live_text_box_draft_text
from .status import AgentRunStatus
from .status_prefix import format_agent_status_prefix
from .tmux_activity import (
    TmuxPaneActivityState,
    default_capture_pane_tail,
    note_tmux_for_agent,
    resolve_tmux_session_for_agent,
    update_tmux_pane_activity,
)
from .tmux_probe import (
    default_record_observed_model,
    default_list_tmux_session_starts,
    default_list_tmux_sessions,
    default_list_tmux_window_titles,
    list_acc_tmux_sessions,
)
from .tracker_state import (
    all_tracker_agents,
    default_state_dir,
    phrase_automation_link_from_agent,
    phrase_automation_link_from_registry,
    read_session_registry,
    read_tracker_state,
    registry_rows_with_phrase_automation_link,
)

import importlib as _importlib


def _facade():
    """Return the facade module agent_monitor.runner (lazy import avoids a cycle).

    Parameters: none.
    Returns: the agent_monitor.runner module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'runner')


def _impl_AgentMonitorRunner__update_attachable_session_ids(self, agents: list[dict[str, Any]], registry: list[dict[str, Any]], registry_linked: list[dict[str, Any]], live_tmux: set[str], *, handoff_notes: list[HandoffNote] | None=None, tmux_titles: dict[str, str] | None=None, tmux_models: dict[str, ObservedAgentModel] | None=None):
    """Cache note-to-registry ids that ACC can attach or restore.

    Current ACC launches persist the direct ``PHRASE_AUTOMATION_*`` link in
    ``launch_env``. Older registry rows lack it, so recovery also joins a
    tracker agent's note id or exact prompt/project match through the stable
    feature key. If tracker state is gone too, the registry launch command
    provides the same exact, ambiguity-safe prompt fallback. Saved titles
    corroborate opening aliases when an older launch linked an untitled
    duplicate; those aliases never authorize note metadata synchronization.

    Args:
        agents: Current tracker agent rows.
        registry: Persisted Agent Command Center session rows.
        registry_linked: Registry rows retaining a direct note link.
        live_tmux: Currently live ``acc-*`` tmux session names. These are
            preferred, but persisted inactive bookmarks are also attachable.
        handoff_notes: Current in-progress notes used for reboot recovery.
    """
    attachable: dict[str, str] = {}
    live_tmux_by_note: dict[str, str] = {}
    session_id_by_tmux: dict[str, str] = {}
    for entry in registry:
        session_id = str(entry.get("id") or "").strip()
        tmux_name = str(entry.get("tmux_name") or "").strip()
        if session_id and tmux_name:
            session_id_by_tmux[tmux_name] = session_id
    selected_direct, ambiguous_direct = _facade().select_direct_registry_entries_by_note_id(
        registry_linked,
        agents=agents,
        live_tmux=live_tmux,
    )
    direct_candidate_counts: dict[str, int] = {}
    for entry in registry_linked:
        note_id, _notes_file = _facade().phrase_automation_link_from_registry(entry)
        if note_id:
            direct_candidate_counts[note_id] = (
                direct_candidate_counts.get(note_id, 0) + 1
            )
    resolved_duplicates = {
        note_id: session_id
        for note_id, entry in selected_direct.items()
        if direct_candidate_counts.get(note_id, 0) > 1
        and (session_id := str(entry.get("id") or "").strip())
    }
    direct_note_ids = {
        _facade().phrase_automation_link_from_registry(entry)[0]
        for entry in registry_linked
    }
    for note_id, entry in selected_direct.items():
        session_id = str(entry.get("id") or "").strip()
        if note_id and session_id:
            attachable[note_id] = session_id
            tmux_name = str(entry.get("tmux_name") or "").strip()
            if tmux_name in live_tmux:
                live_tmux_by_note[note_id] = tmux_name
    tmux_by_note = {
        note_id: tmux_name
        for note_id, entry in selected_direct.items()
        if (tmux_name := str(entry.get("tmux_name") or "").strip())
    }
    # Resolve saved task identity before tracker/project fallbacks. A
    # restored session may point at a duplicate note while the original
    # retains its published title; it still needs to open the same session.
    recovered_aliases: dict[str, str] = {}
    for note_id, entry in _facade().titled_registry_entries_by_note_id(
        registry, list(handoff_notes or [])
    ).items():
        if note_id in direct_note_ids:
            continue
        session_id = str(entry["id"]).strip()
        attachable[note_id] = session_id
        recovered_aliases[note_id] = session_id
        tmux_name = str(entry.get("tmux_name") or "").strip()
        if tmux_name in live_tmux:
            live_tmux_by_note[note_id] = tmux_name
    if recovered_aliases != self._recovered_session_aliases:
        self.logger.info(
            "agent_monitor/runner.py:session_aliases_recovered",
            count=len(recovered_aliases),
            aliases=dict(sorted(recovered_aliases.items())[:_facade()._IDENTITY_LOG_LIMIT]),
        )
        self._recovered_session_aliases = recovered_aliases
    for agent in agents:
        note_id, _notes_file = _facade().phrase_automation_link_from_agent(agent)
        if not note_id or note_id in attachable or note_id in direct_note_ids:
            continue
        session = _facade().resolve_tmux_session_for_agent(
            agent,
            registry,
            note_tmux=_facade().note_tmux_for_agent(agent, tmux_by_note),
            live_tmux=live_tmux,
        )
        session_id = session_id_by_tmux.get(session or "")
        if not session_id:
            session_id = self._registry_session_id_for_agent(agent, registry)
        if session_id:
            attachable[note_id] = session_id
            if session in live_tmux:
                live_tmux_by_note[note_id] = session
    contested_claims = _facade().contested_handoff_note_ids(
        agents,
        list(handoff_notes or []),
        tmux_sessions=live_tmux,
        registry_tmux_by_note=tmux_by_note,
    )
    if contested_claims != self._contested_handoff_claims:
        self._contested_handoff_claims = contested_claims
        if contested_claims:
            # Left unassigned on purpose: two notes correlating to one live
            # run is exactly how a title/worktree leaks onto a foreign task.
            self.logger.warn(
                "agent_monitor/runner.py:contested_handoff_claims",
                agent_count=len(contested_claims),
                claims={
                    identity: list(note_ids)
                    for identity, note_ids in sorted(
                        contested_claims.items()
                    )[:_facade()._IDENTITY_LOG_LIMIT]
                },
            )
    for note_id, agent in _facade().active_handoff_agents_by_note_id(
        agents,
        list(handoff_notes or []),
        tmux_sessions=live_tmux,
        registry_tmux_by_note=tmux_by_note,
    ).items():
        if note_id in attachable or note_id in direct_note_ids:
            continue
        session = _facade().resolve_tmux_session_for_agent(
            agent,
            registry,
            note_tmux=_facade().note_tmux_for_agent(agent, tmux_by_note),
            live_tmux=live_tmux,
        )
        session_id = session_id_by_tmux.get(session or "")
        if not session_id:
            session_id = self._registry_session_id_for_agent(agent, registry)
        if session_id:
            attachable[note_id] = session_id
            if session in live_tmux:
                live_tmux_by_note[note_id] = session
    for note_id, entry in _facade().attachable_registry_entries_by_note_id(
        registry,
        list(handoff_notes or []),
    ).items():
        if note_id in attachable or note_id in direct_note_ids:
            continue
        session_id = str(entry.get("id") or "").strip()
        if session_id:
            attachable[note_id] = session_id
            tmux_name = str(entry.get("tmux_name") or "").strip()
            if tmux_name in live_tmux:
                live_tmux_by_note[note_id] = tmux_name
    with self._lock:
        previous = dict(self._attachable_session_ids_by_note)
        self._attachable_session_ids_by_note = attachable
        self._live_tmux_by_note = dict(live_tmux_by_note)
    if attachable != previous:
        self.logger.info(
            "agent_monitor/runner.py:session_links_changed",
            linked_count=len(attachable),
            added=sorted(set(attachable) - set(previous)),
            removed=sorted(set(previous) - set(attachable)),
        )
    with self._lock:
        previous_resolved = dict(
            self._resolved_duplicate_session_ids_by_note
        )
        self._resolved_duplicate_session_ids_by_note = resolved_duplicates
    if resolved_duplicates != previous_resolved:
        examples = dict(
            list(sorted(resolved_duplicates.items()))[:_facade()._IDENTITY_LOG_LIMIT]
        )
        self.logger.info(
            "agent_monitor/runner.py:duplicate_direct_note_links_resolved",
            resolved_count=len(resolved_duplicates),
            examples=examples,
            omitted_count=max(len(resolved_duplicates) - len(examples), 0),
        )
    with self._lock:
        previous_ambiguous = dict(self._ambiguous_direct_session_ids_by_note)
        self._ambiguous_direct_session_ids_by_note = ambiguous_direct
    if ambiguous_direct != previous_ambiguous:
        examples = dict(
            list(sorted(ambiguous_direct.items()))[:_facade()._IDENTITY_LOG_LIMIT]
        )
        self.logger.warn(
            "agent_monitor/runner.py:ambiguous_direct_note_links_changed",
            ambiguous_count=len(ambiguous_direct),
            examples={
                note_id: list(session_ids)
                for note_id, session_ids in examples.items()
            },
            omitted_count=max(len(ambiguous_direct) - len(examples), 0),
        )
    # Opening aliases never authorize note metadata updates, even if the
    # duplicate was archived or its registry link has since disappeared.
    aliased_sessions = {
        live_tmux_by_note[note_id]
        for note_id in recovered_aliases
        if note_id in live_tmux_by_note
    }
    with self._lock:
        previous_titles = dict(self._live_titles_by_note)
        if tmux_titles is None:
            titles = {
                note_id: previous_titles[note_id]
                for note_id in live_tmux_by_note
                if note_id in previous_titles
                and live_tmux_by_note[note_id] not in aliased_sessions
            }
        else:
            # One tmux pane has one title, so it describes one task. When
            # several notes resolved to the same session the ownership is
            # unknown: publishing the title to all of them is what copied
            # one AI description (and its worktree) onto foreign tasks.
            notes_per_session: dict[str, int] = {}
            for tmux_name in live_tmux_by_note.values():
                notes_per_session[tmux_name] = (
                    notes_per_session.get(tmux_name, 0) + 1
                )
            shared_sessions = {
                tmux_name
                for tmux_name, count in notes_per_session.items()
                if count > 1 and tmux_name not in aliased_sessions
            }
            if shared_sessions:
                self.logger.warn(
                    "agent_monitor/runner.py:shared_session_titles_skipped",
                    sessions=sorted(shared_sessions)[:_facade()._IDENTITY_LOG_LIMIT],
                    note_ids=sorted(
                        note_id
                        for note_id, tmux_name in live_tmux_by_note.items()
                        if tmux_name in shared_sessions
                    )[:_facade()._IDENTITY_LOG_LIMIT],
                )
            titles = {
                note_id: title
                for note_id, tmux_name in live_tmux_by_note.items()
                if tmux_name not in shared_sessions | aliased_sessions
                and (title := " ".join(tmux_titles.get(tmux_name, "").split()))
            }
        self._live_titles_by_note = titles
    if self._sync_note_task is not None:
        # Persist newly observed titles on their linked notes so the AI
        # summary survives reboots. Removals are deliberately ignored: a
        # dead session must not erase the stored summary.
        for note_id, title in titles.items():
            if previous_titles.get(note_id) == title:
                continue
            try:
                self._sync_note_task(note_id, title)
            except Exception as error:  # pragma: no cover - defensive worker boundary
                self.logger.warn(
                    "agent_monitor/runner.py:note_task_sync_failed",
                    note_id=note_id,
                    title=title,
                    error=str(error),
                )
    if titles != previous_titles:
        self.logger.info(
            "agent_monitor/runner.py:live_titles_changed",
            linked_count=len(titles),
            added=sorted(set(titles) - set(previous_titles)),
            removed=sorted(set(previous_titles) - set(titles)),
        )
    # Opening aliases are read-only. Do not overwrite either copy's
    # metadata with a model observed through a shared session identity.
    model_changed = self._update_live_models(
        {
            note_id: session
            for note_id, session in live_tmux_by_note.items()
            if session not in aliased_sessions
        },
        tmux_models or {},
    )
    return titles != previous_titles or model_changed


def _impl_AgentMonitorRunner__update_live_models(self, live_tmux_by_note: dict[str, str], tmux_models: dict[str, ObservedAgentModel]):
    """Cache and persist model changes observed in live Claude/Codex panes."""
    session_models = {
        session: observed.launch_model
        for session, observed in tmux_models.items()
    }
    with self._lock:
        previous_sessions = dict(self._observed_models_by_session)
        self._observed_models_by_session = session_models
    for session_name, model in session_models.items():
        if previous_sessions.get(session_name) == model:
            continue
        try:
            persisted = bool(self._record_observed_model(session_name, model))
        except Exception as error:  # pragma: no cover - defensive worker boundary
            persisted = False
            self.logger.warn(
                "agent_monitor/runner.py:model_persist_failed",
                session=session_name,
                model=model,
                error=str(error),
            )
        self.logger.info(
            "agent_monitor/runner.py:live_model_changed",
            session=session_name,
            model=model,
            persisted=persisted,
        )

    live_models_by_note = {
        note_id: tmux_models[tmux_name].note_model
        for note_id, tmux_name in live_tmux_by_note.items()
        if tmux_name in tmux_models
    }
    with self._lock:
        previous_notes = dict(self._live_models_by_note)
        self._live_models_by_note = live_models_by_note
    if self._sync_note_model is not None:
        for note_id, model in live_models_by_note.items():
            if previous_notes.get(note_id) == model:
                continue
            try:
                self._sync_note_model(note_id, model)
            except Exception as error:  # pragma: no cover - defensive worker boundary
                self.logger.warn(
                    "agent_monitor/runner.py:note_model_sync_failed",
                    note_id=note_id,
                    model=model,
                    error=str(error),
                )
    if live_models_by_note != previous_notes:
        self.logger.info(
            "agent_monitor/runner.py:live_note_models_changed",
            linked_count=len(live_models_by_note),
            added=sorted(set(live_models_by_note) - set(previous_notes)),
            removed=sorted(set(previous_notes) - set(live_models_by_note)),
        )
    return live_models_by_note != previous_notes or session_models != previous_sessions


def _impl_AgentMonitorRunner_get_live_title(self, note_id: str):
    """Return the cached generated Kitty title for a live note session."""
    normalized = (note_id or "").strip()
    if not normalized:
        return None
    with self._lock:
        return self._live_titles_by_note.get(normalized)


def _impl_AgentMonitorRunner_note_ids_for_window_title(self, title: str):
    """Return in-progress note ids whose live Kitty title matches ``title``.

    Used by § + 0 so the focused console maps to the exact linked note via
    the live tmux/Kitty title snapshot (not every session on the project).

    Args:
        title: Focused OS window title (full ACC form or AI summary).

    Returns:
        Matching note ids, tightest match first; empty when none.
    """
    from ..code_review.sessions import match_note_ids_for_agent_title

    with self._lock:
        pairs = list(self._live_titles_by_note.items())
    return match_note_ids_for_agent_title(pairs, title)


def _impl_AgentMonitorRunner_get_live_model(self, note_id: str):
    """Return the cached canonical model reported by a linked live pane."""
    normalized = (note_id or "").strip()
    if not normalized:
        return None
    with self._lock:
        return self._live_models_by_note.get(normalized)


def _impl_AgentMonitorRunner__resolve_tmux_session_starts(self, live_tmux: set[str]):
    """Return creation instants for the live ACC sessions, probing on demand.

    A session's creation time never changes, so the probe only runs when a
    session appears that is not cached yet; dead sessions are pruned so a
    recycled name can never inherit a stale start. Failures degrade to the
    cached map — startup classification may miss one new session rather
    than the poll cycle dying.

    Args:
        live_tmux: Currently live ``acc-*`` session names.

    Returns:
        Session name → UTC start instant for the live sessions only.
    """
    cached = {
        name: started
        for name, started in self._cached_tmux_starts.items()
        if name in live_tmux
    }
    if not live_tmux - cached.keys():
        self._cached_tmux_starts = cached
        return cached
    try:
        probed = self._list_tmux_session_starts() or {}
    except Exception as error:  # pragma: no cover - defensive worker boundary
        self.logger.warn(
            "agent_monitor/runner.py:session_start_probe_failed",
            error=str(error),
        )
        self._cached_tmux_starts = cached
        return cached
    cached.update(
        {name: started for name, started in probed.items() if name in live_tmux}
    )
    self._cached_tmux_starts = cached
    return cached


def _impl_AgentMonitorRunner__read_live_tmux_window_titles(self):
    """Probe generated titles without stopping monitor polling on failure."""
    try:
        return self._list_tmux_window_titles()
    except Exception as error:  # pragma: no cover - defensive worker boundary
        self.logger.warn("agent_monitor/runner.py:live_title_probe_failed", error=str(error))
        return None


def _impl_AgentMonitorRunner__registry_session_id_for_agent(agent: dict[str, Any], registry: list[dict[str, Any]]):
    """Return one registry id sharing an agent's stable feature key.

    Args:
        agent: Tracker record that may retain a direct note id after tmux
            has disappeared during reboot.
        registry: Persisted Agent Command Center session rows.

    Returns:
        The unique matching registry id, or an empty string when absent or
        ambiguous.
    """
    feature_key = str(agent.get("feature_key") or "").strip()
    kind = str(agent.get("kind") or "").strip()
    if not feature_key:
        return ""
    matches: list[str] = []
    for entry in registry:
        launch_env = entry.get("launch_env") or {}
        if not isinstance(launch_env, dict):
            continue
        if str(launch_env.get("CODEX_AGENT_FEATURE_KEY") or "").strip() != feature_key:
            continue
        if kind and str(entry.get("kind") or "").strip() != kind:
            continue
        session_id = str(entry.get("id") or "").strip()
        if session_id:
            matches.append(session_id)
    return matches[0] if len(matches) == 1 else ""


