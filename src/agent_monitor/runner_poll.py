"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/runner.py (SRP split): poll.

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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "runner")


def _impl_AgentMonitorRunner_poll_once(self, now: datetime | None=None, *, refresh_panes: bool=True):
    """Refresh live ownership, review targets and statuses for one monitor cycle.

    Parameters: self - monitor instance; now - optional poll clock;
        refresh_panes - whether to refresh cached terminal observations.
    Returns: current note statuses keyed by note id.
    """
    print(f"self={object.__repr__(self)} now={now} refresh_panes={refresh_panes}")
    reference = now or _facade().datetime.now(_facade().timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=_facade().timezone.utc)
    state = self._read_state()
    registry = self._read_registry()
    all_agents = _facade().all_tracker_agents(state)
    handoff_notes = self._read_handoff_notes() if self._read_handoff_notes else []
    registry_linked = _facade().registry_rows_with_phrase_automation_link(registry)
    tmux_sessions = _facade().list_acc_tmux_sessions(self._list_tmux)
    live_tmux = set(tmux_sessions)
    tmux_starts = self._resolve_tmux_session_starts(live_tmux)
    refresh_panes = refresh_panes or live_tmux != self._cached_live_tmux
    pane_models: dict[str, _facade().ObservedAgentModel] = {}
    pane_texts: dict[str, str] = {}

    def _observe_pane(session_name: str, pane_text: str) -> None:
        """Cache a captured pane and its observed model.

        Parameters: session_name - exact tmux pane identity; pane_text - captured output.
        Returns: None.
        """
        print(f"session_name={session_name} pane_text=<private>")
        pane_texts[session_name] = pane_text
        kind = _facade().session_kind_from_tmux_name(session_name)
        observed = _facade().observe_agent_model(kind, pane_text)
        if observed is not None:
            pane_models[session_name] = observed
        print(None)

    if refresh_panes:
        tmux_writes = _facade().update_tmux_pane_activity(
            tmux_sessions,
            state=self._tmux_activity_state,
            now=reference,
            capture_pane_tail=self._capture_pane_tail,
            history_size_for=self._history_size_for,
            on_pane_capture=_observe_pane,
            logger=self.logger,
        )
        tmux_titles = self._read_live_tmux_window_titles()
        self._cached_pane_models = dict(pane_models)
        self._cached_pane_texts = dict(pane_texts)
        self._cached_tmux_writes = dict(tmux_writes)
        self._cached_tmux_titles = dict(tmux_titles or {})
        self._cached_live_tmux = live_tmux
    else:
        pane_models = {
            name: model
            for name, model in self._cached_pane_models.items()
            if name in live_tmux
        }
        pane_texts = {
            name: text
            for name, text in self._cached_pane_texts.items()
            if name in live_tmux
        }
        tmux_writes = {
            name: written_at
            for name, written_at in self._cached_tmux_writes.items()
            if name in live_tmux
        }
        tmux_titles = {
            name: title
            for name, title in self._cached_tmux_titles.items()
            if name in live_tmux
        }
    working_now = self._working_sessions(tmux_writes, reference)
    auto_shutdown_armed = False
    if self._auto_shutdown is not None:
        # Fold this poll's fleet into the idle tracker. While armed this
        # powers the system off once every agent session has been quiet past
        # the window; it never fires with zero agents. The controller is a
        # no-op until the operator arms it via the notes-overlay hotkey.
        try:
            self._auto_shutdown.observe(
                live_sessions=tmux_sessions,
                last_writes=tmux_writes,
                working_sessions=working_now,
                now=reference,
            )
            auto_shutdown_armed = self._auto_shutdown.is_armed
        except Exception as error:  # pragma: no cover - defensive worker boundary
            self.logger.error(
                "agent_monitor/runner.py:auto_shutdown_failed",
                error=str(error),
            )
    title_changed = self._update_attachable_session_ids(
        all_agents,
        registry,
        registry_linked,
        set(tmux_sessions),
        handoff_notes=handoff_notes,
        tmux_titles=tmux_titles,
        tmux_models=pane_models,
    )
    # Recovery must precede review discovery: exact live registry panes
    # remain actionable after a completed tracker row has expired.
    with self._lock:
        note_session_ids = dict(self._attachable_session_ids_by_note)
    review_sessions = _facade().build_review_sessions(
        all_agents,
        registry=registry,
        tmux_sessions=tmux_sessions,
        resolve_project_path=self._review_worktree_resolver.resolve,
        in_progress_note_ids={item.note_id for item in handoff_notes},
        tmux_titles=tmux_titles,
        note_session_ids=note_session_ids,
    )
    snapshot = _facade().read_published_snapshot(_facade().published_snapshot_path(self._state_dir))
    scopes = self._review_worktree_scopes(snapshot)
    # Scopes hold only fresh terminals with one published row.
    features = {row["tmux_name"]: _facade().published_worktree_features(row)
                for row in snapshot.get("entries", ()) if isinstance(row, dict) and row.get("tmux_name") in scopes}
    review_sessions = [
        _facade().replace(session, review_worktrees=scopes.get(session.tmux_name, ()),
                          worktree_features=features.get(session.tmux_name, ()))
        for session in review_sessions
    ]
    with self._lock:
        self._review_sessions = review_sessions
    if self.review_sessions_ready is not None:
        self.review_sessions_ready.set()
    _facade().ingest_attention_from_notify_logs(
        all_agents,
        state=self._notify_tail_state,
        now=reference,
        pulses_path=_facade().default_pulses_path(self._state_dir),
        ttl_seconds=self._attention_ttl_seconds,
    )
    attention_pulses = _facade().latest_attention_pulse_at(
        now=reference,
        ttl_seconds=self._attention_ttl_seconds,
        pulses_path=_facade().default_pulses_path(self._state_dir),
    )
    local_mapped = _facade().map_tracker_agents_to_note_statuses(
        all_agents,
        tmux_sessions=tmux_sessions,
        attention_pulse_at=attention_pulses,
        registry=registry,
        handoff_notes=handoff_notes,
        tmux_writes=tmux_writes,
        tmux_starts=tmux_starts,
        pane_texts=pane_texts,
        inactive_done_seconds=self._inactive_done_seconds,
        idle_done_threshold_seconds=self._idle_done_threshold_seconds,
        now=reference,
    )
    # Prefer ACC-published lifecycle phases when the snapshot is fresh so
    # phrase_automation is a consumer, not the sole owner of phase derivation.
    # The tmux probes or the snapshot read can outlast an ACC publish.
    # Let the loader sample the clock after reading the snapshot so a new
    # publication cannot appear to be in the future and trigger fallback.
    published = _facade().load_published_note_statuses(
        state_dir=self._state_dir,
        now=now,
    )
    published = self._published_with_grace(published, now=now)
    with self._lock:
        session_by_note = dict(self._live_tmux_by_note)
    mapped = _facade().merge_published_statuses(
        local_mapped, published, session_by_note=session_by_note
    )
    # Sticky phases survive reboots/reloads: remember the terminal phase and
    # any unsent draft while the pane is alive, then replay it onto runs
    # whose tmux session is gone so a DONE note does not fall back to blank.
    mapped = self._apply_phase_memory(mapped, pane_texts=pane_texts, now=reference)
    changed = self._apply_snapshot(mapped, reference)
    if self.terminal_store is not None and refresh_panes:
        if self._terminal_recovery is None:
            self._terminal_recovery = _facade().TerminalRecovery()
        recovered = self._terminal_recovery.observe(
            self.terminal_store, snapshot, live_tmux if tmux_titles is not None else None,
            registry, set(session_by_note),
            now or _facade().datetime.now(_facade().timezone.utc),
        )
        changed = changed or bool(recovered)
    # Kitty outlines are owned by ACC's tracker process — never apply here
    # so a PA reload cannot clear or stop refreshing edge frames.
    self._sync_kitty_outlines(mapped)
    # While a shutdown is armed the notes overlay shows a live countdown, so
    # force a repaint every poll even when no note status changed (a live
    # agent session need not be linked to an in-progress note).
    if auto_shutdown_armed:
        changed = True
    if (changed or title_changed) and self._on_change is not None:
        self._on_change()
    print(mapped)
    return mapped


def _impl_AgentMonitorRunner__review_worktree_scopes(snapshot: dict):
    """Index current edit scope only by exact tmux session identity.

    Parameters: snapshot - published ACC status.
    Returns: edited checkout paths for each unique live terminal.
    """
    print(f"snapshot={object.__repr__(snapshot)}")
    scopes = {}
    duplicates = set()
    if _facade().snapshot_is_fresh(snapshot):
        for row in snapshot.get("entries", ()):
            name = row.get("tmux_name") if isinstance(row, dict) else None
            if isinstance(name, str) and name:
                if name in scopes:
                    duplicates.add(name)
                scopes[name] = _facade().edited_worktrees(row)
    result = {name: paths for name, paths in scopes.items() if name not in duplicates}
    print(result)
    return result


def _impl_AgentMonitorRunner__published_with_grace(self, published: dict[str, AgentRunStatus], *, now: datetime | None):
    """Retain ACC's last note ownership through a short snapshot gap.

    Args:
        published: Fresh statuses returned by the ACC snapshot reader.
        now: Injected poll clock, or None for the current wall clock.

    Returns:
        Fresh statuses, a briefly retained prior set, or the empty input
        once the publication gap exceeds the grace interval.
    """
    reference = now or _facade().datetime.now(_facade().timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=_facade().timezone.utc)
    if published:
        if self._published_grace_active:
            self.logger.info("agent_monitor/runner.py:acc_snapshot_recovered")
        self._last_published_statuses = dict(published)
        self._last_published_at = reference
        self._published_grace_active = False
        return published
    last_at = self._last_published_at
    if last_at is not None:
        gap_seconds = (reference - last_at).total_seconds()
        if 0 <= gap_seconds <= _facade().PUBLISHED_STATUS_GRACE_SECONDS:
            if not self._published_grace_active:
                self.logger.warn(
                    "agent_monitor/runner.py:acc_snapshot_gap",
                    gap_seconds=round(gap_seconds, 2),
                )
            self._published_grace_active = True
            return dict(self._last_published_statuses)
    if self._published_grace_active:
        self.logger.warn("agent_monitor/runner.py:acc_snapshot_gap_expired")
    self._published_grace_active = False
    return published


def _impl_AgentMonitorRunner__apply_phase_memory(self, mapped: dict[str, AgentRunStatus], *, pane_texts: dict[str, str], now: datetime):
    """Record sticky phases for live runs and replay them onto dead ones.

    Args:
        mapped: note_id → status derived by this poll cycle.
        pane_texts: tmux session name → captured pane tail from this poll,
            used to harvest unsent input-box drafts.
        now: Reference clock stamped on journal entries.

    Returns:
        The status map with remembered phases replayed; the input map
        unchanged when the journal is unavailable (never fatal to a poll).
    """
    with self._lock:
        live_by_note = dict(self._live_tmux_by_note)
    drafts: dict[str, str] = {}
    for note_id, session_name in live_by_note.items():
        pane_text = pane_texts.get(session_name)
        if not pane_text:
            continue
        draft = _facade().live_text_box_draft_text(pane_text)
        if draft:
            drafts[note_id] = draft
    try:
        self._phase_memory.record(
            mapped,
            drafts=drafts,
            live_note_ids=live_by_note.keys(),
            now=now,
        )
        return self._phase_memory.restore(mapped, live_note_ids=live_by_note.keys())
    except Exception as error:  # pragma: no cover - defensive worker boundary
        self.logger.error(
            "agent_monitor/runner.py:phase_memory_failed",
            error=str(error),
        )
        return mapped


def _impl_AgentMonitorRunner__sync_kitty_outlines(self, mapped: dict[str, AgentRunStatus]):
    """No-op: ACC owns outline apply I/O (kept for call-site compatibility).

    Args:
        mapped: Latest note_id → status snapshot from this poll cycle
            (unused; retained so signatures stay stable for tests/hooks).
    """
    del mapped  # ACC publishes status + applies outlines; PA only consumes.


def _impl_AgentMonitorRunner__working_sessions(self, tmux_writes: Mapping[str, datetime], reference: datetime):
    """Return the agent sessions that are still actually printing output.

    A live tmux window says nothing about whether its agent is busy — a
    finished or parked run keeps its window forever, which is why the fleet
    count read 13 while only two agents were working. The notes list calls a
    run RUNNING when its pane wrote within
    ``idle_done_threshold_seconds``; reuse exactly that rule so the shutdown
    banner and the list agree.

    Args:
        tmux_writes: Session name → last observed pane-write instant, as
            returned by :func:`.tmux_activity.update_tmux_pane_activity`.
            Sessions that have never written are absent and count as idle.
        reference: Poll clock to measure staleness against.

    Returns:
        The subset of session names whose last write is within the
        threshold. Empty when the threshold is disabled (non-positive).
    """
    threshold = self._idle_done_threshold_seconds
    if threshold <= 0:
        return set()
    working: set[str] = set()
    for name, written_at in tmux_writes.items():
        if written_at is None:
            continue
        # A negative age (clock skew / write recorded just after the poll
        # clock) still means "wrote recently", so it stays working.
        if (reference - written_at).total_seconds() <= threshold:
            working.add(name)
    return working


