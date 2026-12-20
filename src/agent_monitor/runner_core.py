"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/runner.py (SRP split): core.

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

from .runner_config import DEFAULT_INACTIVE_DONE_SECONDS, DEFAULT_PANE_POLL_SECONDS, DEFAULT_POLL_SECONDS


def _impl_AgentMonitorRunner___init__(self, *, on_change: Callable[[], None] | None=None, list_tmux_sessions: Callable[[], list[str]] | None=None, list_tmux_window_titles: Callable[[], dict[str, str] | None] | None=None, list_tmux_session_starts: Callable[[], dict[str, datetime]] | None=None, read_state: Callable[[], dict[str, Any]] | None=None, read_registry: Callable[[], list[dict[str, Any]]] | None=None, read_handoff_notes: Callable[[], list[HandoffNote]] | None=None, capture_pane_tail: Callable[[str], str | None] | None=None, history_size_for: Callable[[str], int | None] | None=None, record_observed_model: Callable[[str, str], bool] | None=None, sync_note_model: Callable[[str, str], None] | None=None, sync_note_task: Callable[[str, str], None] | None=None, outline_sync: Any | None=None, auto_shutdown: AutoShutdownController | None=None, state_dir: Path | None=None, poll_seconds: float=DEFAULT_POLL_SECONDS, pane_poll_seconds: float=DEFAULT_PANE_POLL_SECONDS, attention_ttl_seconds: float=120.0, inactive_done_seconds: float=DEFAULT_INACTIVE_DONE_SECONDS, idle_done_threshold_seconds: float=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS, review_worktree_resolver: ReviewWorktreeResolver | None=None, phase_memory: PhaseMemory | None=None, logger=None):
    super(_facade().AgentMonitorRunner, self).__init__(logger)
    self._on_change = on_change
    self._list_tmux = list_tmux_sessions or _facade().default_list_tmux_sessions
    self._list_tmux_window_titles = list_tmux_window_titles or _facade().default_list_tmux_window_titles
    self._list_tmux_session_starts = (
        list_tmux_session_starts or _facade().default_list_tmux_session_starts
    )
    self._read_state = read_state or (lambda: _facade().read_tracker_state())
    self._read_registry = read_registry or (lambda: _facade().read_session_registry())
    self._read_handoff_notes = read_handoff_notes
    self._capture_pane_tail = capture_pane_tail or _facade().default_capture_pane_tail
    # Left as None when not injected so update_tmux_pane_activity() can use its
    # batched one-call-per-poll history lookup instead of one probe per session.
    self._history_size_for = history_size_for
    self._record_observed_model = record_observed_model or _facade().default_record_observed_model
    self._sync_note_model = sync_note_model
    self._sync_note_task = sync_note_task
    # Last logged set of agents two or more notes correlated to, so the
    # ambiguity is reported on change instead of on every poll.
    self._contested_handoff_claims: dict[str, tuple[str, ...]] = {}
    self._recovered_session_aliases: dict[str, str] = {}
    # Intentionally unused: ACC owns outline lifecycle. Accepted for API
    # compatibility with older interceptor builders and tests.
    self._outline_sync = outline_sync
    self._auto_shutdown = auto_shutdown
    self._state_dir = state_dir or _facade().default_state_dir()
    self._poll_seconds = max(float(poll_seconds), _facade().MIN_POLL_SECONDS)
    self._pane_poll_seconds = max(
        float(pane_poll_seconds), _facade().MIN_PANE_POLL_SECONDS
    )
    self._attention_ttl_seconds = max(float(attention_ttl_seconds), 1.0)
    self._inactive_done_seconds = max(float(inactive_done_seconds), 0.0)
    self._idle_done_threshold_seconds = max(float(idle_done_threshold_seconds), 0.0)
    self._review_worktree_resolver = review_worktree_resolver or _facade().ReviewWorktreeResolver(
        logger=logger
    )
    self._phase_memory = phase_memory or _facade().PhaseMemory(logger=logger)
    self._stop = _facade().threading.Event()
    self._thread: _facade().threading.Thread | None = None
    self._lock = _facade().threading.RLock()
    self._statuses: dict[str, _facade().AgentRunStatus] = {}
    self._last_published_statuses: dict[str, _facade().AgentRunStatus] = {}
    self._last_published_at: _facade().datetime | None = None
    self._published_grace_active = False
    self._attachable_session_ids_by_note: dict[str, str] = {}
    self._ambiguous_direct_session_ids_by_note: dict[str, tuple[str, ...]] = {}
    self._resolved_duplicate_session_ids_by_note: dict[str, str] = {}
    self._live_tmux_by_note: dict[str, str] = {}
    self._live_titles_by_note: dict[str, str] = {}
    self._live_models_by_note: dict[str, str] = {}
    self._observed_models_by_session: dict[str, str] = {}
    self._review_sessions: list[_facade().ReviewSession] = []
    self._prefix_snapshot: dict[str, str] = {}
    self._notify_tail_state = _facade().NotifyLogTailState()
    self._tmux_activity_state = _facade().TmuxPaneActivityState()
    self._cached_pane_models: dict[str, _facade().ObservedAgentModel] = {}
    self._cached_pane_texts: dict[str, str] = {}
    self._cached_tmux_writes: dict[str, _facade().datetime] = {}
    self._cached_tmux_titles: dict[str, str] = {}
    self._cached_live_tmux: set[str] = set()
    self._cached_tmux_starts: dict[str, _facade().datetime] = {}


def _impl_AgentMonitorRunner_get_status(self, note_id: str):
    """Return the latest snapshot for one in-progress note id."""
    normalized = (note_id or "").strip()
    if not normalized:
        return None
    with self._lock:
        return self._statuses.get(normalized)


def _impl_AgentMonitorRunner_snapshot_prefixes(self):
    """Return rendered prefix strings keyed by note id (test/diagnostic aid)."""
    with self._lock:
        return dict(self._prefix_snapshot)


def _impl_AgentMonitorRunner_get_attachable_session_id(self, note_id: str):
    """Return the ACC registry id linked to ``note_id``, if attachable.

    This is a cached monitor result for the hotkey thread: it never probes
    tmux or reads the registry while keyboard devices are grabbed. ACC's
    attach command restores a missing tmux pane from this persisted id.
    """
    normalized = (note_id or "").strip()
    if not normalized:
        return None
    with self._lock:
        return self._attachable_session_ids_by_note.get(normalized)


def _impl_AgentMonitorRunner_get_live_tmux_session(self, note_id: str):
    """Return the live ``acc-*`` tmux session name linked to ``note_id``.

    Only sessions currently present in ``tmux list-sessions`` are cached
    here, so a non-empty result means the agent is running and may already
    own an on-screen Kitty window. Like :meth:`get_attachable_session_id`
    this is a cached snapshot safe to read from the grabbed hotkey thread:
    the hotkey path uses it to resolve the existing window (off-thread)
    rather than launch a duplicate attach.
    """
    normalized = (note_id or "").strip()
    if not normalized:
        return None
    with self._lock:
        return self._live_tmux_by_note.get(normalized)


def _impl_AgentMonitorRunner_get_review_sessions(self):
    """Return cached live coding sessions with exact worktree paths."""
    with self._lock:
        return list(self._review_sessions)


def _impl_AgentMonitorRunner_start(self):
    """Start the daemon poll thread."""
    if self._thread is not None:
        return
    self._thread = _facade().threading.Thread(
        target=self._run,
        name="phrase-automation-agent-monitor",
        daemon=True,
    )
    self._thread.start()
    self.logger.info(
        "agent_monitor/runner.py:start",
        poll_seconds=self._poll_seconds,
        pane_poll_seconds=self._pane_poll_seconds,
        inactive_done_seconds=self._inactive_done_seconds,
        idle_done_threshold_seconds=self._idle_done_threshold_seconds,
        state_dir=str(self._state_dir),
    )


def _impl_AgentMonitorRunner_stop(self):
    """Stop the daemon poll thread."""
    self._stop.set()
    if self._thread is not None:
        self._thread.join(timeout=2)
        self._thread = None


def _impl_AgentMonitorRunner__run(self):
    next_pane_poll = 0.0
    while not self._stop.is_set():
        try:
            now = _facade().time.monotonic()
            refresh_panes = now >= next_pane_poll
            self.poll_once(refresh_panes=refresh_panes)
            if refresh_panes:
                next_pane_poll = _facade().time.monotonic() + self._pane_poll_seconds
        except Exception as error:  # pragma: no cover - defensive worker boundary
            if self.logger is not None:
                self.logger.error("agent_monitor/runner.py:poll_failed", error=str(error))
        self._stop.wait(self._poll_seconds)


def _impl_AgentMonitorRunner__apply_snapshot(self, mapped: dict[str, AgentRunStatus], now: datetime):
    prefixes = {
        note_id: _facade().format_agent_status_prefix(status, now=now)
        for note_id, status in mapped.items()
    }
    # Every phase renders a live "— Ns ago" suffix (DONE included), so any
    # visible badge keeps the redraw clock ticking.
    ticking = bool(mapped)
    with self._lock:
        previous = dict(self._statuses)
        self._statuses = mapped
        changed = prefixes != self._prefix_snapshot or ticking
        self._prefix_snapshot = prefixes
    for note_id, status in mapped.items():
        previous_status = previous.get(note_id)
        if previous_status is not None and previous_status.phase == status.phase:
            continue
        self.logger.info(
            "agent_monitor/runner.py:status_phase_changed",
            note_id=note_id,
            previous_phase=(
                previous_status.phase.value if previous_status is not None else None
            ),
            phase=status.phase.value,
        )
    return changed


