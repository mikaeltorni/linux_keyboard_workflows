"""Background daemon polling tmux and tracker state for agent-run prefixes."""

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
    published_snapshot_path, published_worktree_features, read_published_snapshot, snapshot_is_fresh,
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

from .runner_config import DEFAULT_INACTIVE_DONE_SECONDS, DEFAULT_PANE_POLL_SECONDS, DEFAULT_POLL_SECONDS, MIN_PANE_POLL_SECONDS, MIN_POLL_SECONDS, PUBLISHED_STATUS_GRACE_SECONDS, _IDENTITY_LOG_LIMIT
from .runner_core import _impl_AgentMonitorRunner___init__, _impl_AgentMonitorRunner__apply_snapshot, _impl_AgentMonitorRunner__run, _impl_AgentMonitorRunner_get_attachable_session_id, _impl_AgentMonitorRunner_get_live_tmux_session, _impl_AgentMonitorRunner_get_review_sessions, _impl_AgentMonitorRunner_get_status, _impl_AgentMonitorRunner_snapshot_prefixes, _impl_AgentMonitorRunner_start, _impl_AgentMonitorRunner_stop
from .runner_poll import _impl_AgentMonitorRunner__apply_phase_memory, _impl_AgentMonitorRunner__published_with_grace, _impl_AgentMonitorRunner__review_worktree_scopes, _impl_AgentMonitorRunner__sync_kitty_outlines, _impl_AgentMonitorRunner__working_sessions, _impl_AgentMonitorRunner_poll_once
from .runner_sessions import _impl_AgentMonitorRunner__read_live_tmux_window_titles, _impl_AgentMonitorRunner__registry_session_id_for_agent, _impl_AgentMonitorRunner__resolve_tmux_session_starts, _impl_AgentMonitorRunner__update_attachable_session_ids, _impl_AgentMonitorRunner__update_live_models, _impl_AgentMonitorRunner_get_live_model, _impl_AgentMonitorRunner_get_live_title, _impl_AgentMonitorRunner_note_ids_for_window_title



class AgentMonitorRunner(BaseComponent):
    """Poll tracker state and tmux sessions; refresh linked in-progress prefixes.

Args:
    on_change: Callback invoked when rendered prefixes may have changed; must
        be non-blocking (the interceptor wakes the hotkey thread from here).
    list_tmux_sessions: Injectable tmux listing callable for tests.
    list_tmux_window_titles: Injectable live ``acc-*`` title probe.
    list_tmux_session_starts: Injectable ``#{session_created}`` probe used
        to distinguish newly opened shells from runs during startup.
    read_state: Injectable tracker ``state.json`` reader.
    read_registry: Injectable ACC session registry reader.
    read_handoff_notes: Injectable reader for linked in-progress notes.
    poll_seconds: Background poll interval (default
        :data:`DEFAULT_POLL_SECONDS`, floored at :data:`MIN_POLL_SECONDS`).
    pane_poll_seconds: Expensive tmux pane-capture interval (default
        :data:`DEFAULT_PANE_POLL_SECONDS`, floored at
        :data:`MIN_PANE_POLL_SECONDS`). Tracker snapshots still use
        ``poll_seconds`` between pane captures.
    attention_ttl_seconds: How long ``ATTN`` stays visible after a pulse.
    inactive_done_seconds: Grace interval before an ended tracker turn with
        a still-live, inactive tmux shell renders ``DONE``.
    idle_done_threshold_seconds: Seconds without genuine pane activity
        before an alive run may flip to ``DONE``/``DRAFT`` (default
        :data:`DEFAULT_IDLE_DONE_THRESHOLD_SECONDS`).
    capture_pane_tail: Injectable tmux capture used for activity and model
        observation.
    history_size_for: Injectable tmux history-size probe.
    record_observed_model: Callback that persists a changed model in ACC's
        session registry.
    sync_note_model: Callback that updates a linked in-progress note's
        canonical model after a live pane reports it.
    sync_note_task: Callback that persists a linked in-progress note's
        observed AI task summary (the generated window title) so it
        survives reboots. Only invoked with non-empty titles; a vanished
        session never clears a previously persisted summary.
    outline_sync: Deprecated no-op. Kitty outlines are owned by Agent
        Command Center; kept only so older call sites keep constructing
        without error. Prefer omitting this argument.
    auto_shutdown: Optional idle-agent shutdown controller. Each poll folds
        the live agent sessions and their last-write instants into it so an
        operator-armed shutdown can power the system off once every agent
        tmux session has gone quiet. The controller only fires while armed
        (via the notes-overlay hotkey) and never with zero agents. ``None``
        omits the behavior entirely.
    phase_memory: Optional sticky-phase journal. Persists DRAFT/
        INTERRUPTED/STOPPED phases (plus unsent draft text) across reboots
        and PA reloads, and replays them onto runs whose tmux pane is gone.
        ``None`` builds the default XDG-state-backed journal.
    logger: Shared application logger."""
    review_sessions_ready: threading.Event | None = None

    terminal_store = None

    _terminal_recovery: TerminalRecovery | None = None

    def __init__(self, *, on_change: Callable[[], None] | None=None, list_tmux_sessions: Callable[[], list[str]] | None=None, list_tmux_window_titles: Callable[[], dict[str, str] | None] | None=None, list_tmux_session_starts: Callable[[], dict[str, datetime]] | None=None, read_state: Callable[[], dict[str, Any]] | None=None, read_registry: Callable[[], list[dict[str, Any]]] | None=None, read_handoff_notes: Callable[[], list[HandoffNote]] | None=None, capture_pane_tail: Callable[[str], str | None] | None=None, history_size_for: Callable[[str], int | None] | None=None, record_observed_model: Callable[[str, str], bool] | None=None, sync_note_model: Callable[[str, str], None] | None=None, sync_note_task: Callable[[str, str], None] | None=None, outline_sync: Any | None=None, auto_shutdown: AutoShutdownController | None=None, state_dir: Path | None=None, poll_seconds: float=DEFAULT_POLL_SECONDS, pane_poll_seconds: float=DEFAULT_PANE_POLL_SECONDS, attention_ttl_seconds: float=120.0, inactive_done_seconds: float=DEFAULT_INACTIVE_DONE_SECONDS, idle_done_threshold_seconds: float=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS, review_worktree_resolver: ReviewWorktreeResolver | None=None, phase_memory: PhaseMemory | None=None, logger=None):
        return _impl_AgentMonitorRunner___init__(self, on_change=on_change, list_tmux_sessions=list_tmux_sessions, list_tmux_window_titles=list_tmux_window_titles, list_tmux_session_starts=list_tmux_session_starts, read_state=read_state, read_registry=read_registry, read_handoff_notes=read_handoff_notes, capture_pane_tail=capture_pane_tail, history_size_for=history_size_for, record_observed_model=record_observed_model, sync_note_model=sync_note_model, sync_note_task=sync_note_task, outline_sync=outline_sync, auto_shutdown=auto_shutdown, state_dir=state_dir, poll_seconds=poll_seconds, pane_poll_seconds=pane_poll_seconds, attention_ttl_seconds=attention_ttl_seconds, inactive_done_seconds=inactive_done_seconds, idle_done_threshold_seconds=idle_done_threshold_seconds, review_worktree_resolver=review_worktree_resolver, phase_memory=phase_memory, logger=logger)
    def get_status(self, note_id: str):
        return _impl_AgentMonitorRunner_get_status(self, note_id)
    def snapshot_prefixes(self):
        return _impl_AgentMonitorRunner_snapshot_prefixes(self)
    def get_attachable_session_id(self, note_id: str):
        return _impl_AgentMonitorRunner_get_attachable_session_id(self, note_id)
    def get_live_tmux_session(self, note_id: str):
        return _impl_AgentMonitorRunner_get_live_tmux_session(self, note_id)
    def get_review_sessions(self):
        return _impl_AgentMonitorRunner_get_review_sessions(self)
    def start(self):
        return _impl_AgentMonitorRunner_start(self)
    def stop(self):
        return _impl_AgentMonitorRunner_stop(self)
    def poll_once(self, now: datetime | None=None, *, refresh_panes: bool=True):
        return _impl_AgentMonitorRunner_poll_once(self, now, refresh_panes=refresh_panes)
    @staticmethod
    def _review_worktree_scopes(snapshot: dict):
        return _impl_AgentMonitorRunner__review_worktree_scopes(snapshot)
    def _published_with_grace(self, published: dict[str, AgentRunStatus], *, now: datetime | None):
        return _impl_AgentMonitorRunner__published_with_grace(self, published, now=now)
    def _apply_phase_memory(self, mapped: dict[str, AgentRunStatus], *, pane_texts: dict[str, str], now: datetime):
        return _impl_AgentMonitorRunner__apply_phase_memory(self, mapped, pane_texts=pane_texts, now=now)
    def _sync_kitty_outlines(self, mapped: dict[str, AgentRunStatus]):
        return _impl_AgentMonitorRunner__sync_kitty_outlines(self, mapped)
    def _working_sessions(self, tmux_writes: Mapping[str, datetime], reference: datetime):
        return _impl_AgentMonitorRunner__working_sessions(self, tmux_writes, reference)
    def _update_attachable_session_ids(self, agents: list[dict[str, Any]], registry: list[dict[str, Any]], registry_linked: list[dict[str, Any]], live_tmux: set[str], *, handoff_notes: list[HandoffNote] | None=None, tmux_titles: dict[str, str] | None=None, tmux_models: dict[str, ObservedAgentModel] | None=None):
        return _impl_AgentMonitorRunner__update_attachable_session_ids(self, agents, registry, registry_linked, live_tmux, handoff_notes=handoff_notes, tmux_titles=tmux_titles, tmux_models=tmux_models)
    def _update_live_models(self, live_tmux_by_note: dict[str, str], tmux_models: dict[str, ObservedAgentModel]):
        return _impl_AgentMonitorRunner__update_live_models(self, live_tmux_by_note, tmux_models)
    def get_live_title(self, note_id: str):
        return _impl_AgentMonitorRunner_get_live_title(self, note_id)
    def note_ids_for_window_title(self, title: str):
        return _impl_AgentMonitorRunner_note_ids_for_window_title(self, title)
    def get_live_model(self, note_id: str):
        return _impl_AgentMonitorRunner_get_live_model(self, note_id)
    def _resolve_tmux_session_starts(self, live_tmux: set[str]):
        return _impl_AgentMonitorRunner__resolve_tmux_session_starts(self, live_tmux)
    def _read_live_tmux_window_titles(self):
        return _impl_AgentMonitorRunner__read_live_tmux_window_titles(self)
    @staticmethod
    def _registry_session_id_for_agent(agent: dict[str, Any], registry: list[dict[str, Any]]):
        return _impl_AgentMonitorRunner__registry_session_id_for_agent(agent, registry)
    def _run(self):
        return _impl_AgentMonitorRunner__run(self)
    def _apply_snapshot(self, mapped: dict[str, AgentRunStatus], now: datetime):
        return _impl_AgentMonitorRunner__apply_snapshot(self, mapped, now)
