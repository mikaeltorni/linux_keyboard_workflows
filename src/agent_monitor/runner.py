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

_IDENTITY_LOG_LIMIT = 10
DEFAULT_INACTIVE_DONE_SECONDS = 120.0
# Badge ages render in whole seconds, so polling faster than once per second only
# repeats the same tracker mapping and overlay wakeup. Keep custom configurations
# bounded at two polls per second to protect the input process from redraw churn.
DEFAULT_POLL_SECONDS = 1.0
MIN_POLL_SECONDS = 0.5
# Capturing every live agent pane starts one tmux client per session. Reuse the
# last pane snapshot when a caller selects a faster lightweight status cadence,
# so a large agent fleet cannot consume a CPU core beside the input loop.
DEFAULT_PANE_POLL_SECONDS = 1.0
MIN_PANE_POLL_SECONDS = 0.5
# ACC can briefly pause publication while its monitor reloads. Keep the last
# observed owner through that gap, then allow local fallback if it persists.
PUBLISHED_STATUS_GRACE_SECONDS = 15.0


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
        logger: Shared application logger.
    """

    review_sessions_ready: threading.Event | None = None
    terminal_store = None
    _terminal_recovery: TerminalRecovery | None = None

    def __init__(
        self,
        *,
        on_change: Callable[[], None] | None = None,
        list_tmux_sessions: Callable[[], list[str]] | None = None,
        list_tmux_window_titles: Callable[[], dict[str, str] | None] | None = None,
        list_tmux_session_starts: Callable[[], dict[str, datetime]] | None = None,
        read_state: Callable[[], dict[str, Any]] | None = None,
        read_registry: Callable[[], list[dict[str, Any]]] | None = None,
        read_handoff_notes: Callable[[], list[HandoffNote]] | None = None,
        capture_pane_tail: Callable[[str], str | None] | None = None,
        history_size_for: Callable[[str], int | None] | None = None,
        record_observed_model: Callable[[str, str], bool] | None = None,
        sync_note_model: Callable[[str, str], None] | None = None,
        sync_note_task: Callable[[str, str], None] | None = None,
        outline_sync: Any | None = None,
        auto_shutdown: AutoShutdownController | None = None,
        state_dir: Path | None = None,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
        pane_poll_seconds: float = DEFAULT_PANE_POLL_SECONDS,
        attention_ttl_seconds: float = 120.0,
        inactive_done_seconds: float = DEFAULT_INACTIVE_DONE_SECONDS,
        idle_done_threshold_seconds: float = DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        review_worktree_resolver: ReviewWorktreeResolver | None = None,
        phase_memory: PhaseMemory | None = None,
        logger=None,
    ):
        super().__init__(logger)
        self._on_change = on_change
        self._list_tmux = list_tmux_sessions or default_list_tmux_sessions
        self._list_tmux_window_titles = list_tmux_window_titles or default_list_tmux_window_titles
        self._list_tmux_session_starts = (
            list_tmux_session_starts or default_list_tmux_session_starts
        )
        self._read_state = read_state or (lambda: read_tracker_state())
        self._read_registry = read_registry or (lambda: read_session_registry())
        self._read_handoff_notes = read_handoff_notes
        self._capture_pane_tail = capture_pane_tail or default_capture_pane_tail
        # Left as None when not injected so update_tmux_pane_activity() can use its
        # batched one-call-per-poll history lookup instead of one probe per session.
        self._history_size_for = history_size_for
        self._record_observed_model = record_observed_model or default_record_observed_model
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
        self._state_dir = state_dir or default_state_dir()
        self._poll_seconds = max(float(poll_seconds), MIN_POLL_SECONDS)
        self._pane_poll_seconds = max(
            float(pane_poll_seconds), MIN_PANE_POLL_SECONDS
        )
        self._attention_ttl_seconds = max(float(attention_ttl_seconds), 1.0)
        self._inactive_done_seconds = max(float(inactive_done_seconds), 0.0)
        self._idle_done_threshold_seconds = max(float(idle_done_threshold_seconds), 0.0)
        self._review_worktree_resolver = review_worktree_resolver or ReviewWorktreeResolver(
            logger=logger
        )
        self._phase_memory = phase_memory or PhaseMemory(logger=logger)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._statuses: dict[str, AgentRunStatus] = {}
        self._last_published_statuses: dict[str, AgentRunStatus] = {}
        self._last_published_at: datetime | None = None
        self._published_grace_active = False
        self._attachable_session_ids_by_note: dict[str, str] = {}
        self._ambiguous_direct_session_ids_by_note: dict[str, tuple[str, ...]] = {}
        self._resolved_duplicate_session_ids_by_note: dict[str, str] = {}
        self._live_tmux_by_note: dict[str, str] = {}
        self._live_titles_by_note: dict[str, str] = {}
        self._live_models_by_note: dict[str, str] = {}
        self._observed_models_by_session: dict[str, str] = {}
        self._review_sessions: list[ReviewSession] = []
        self._prefix_snapshot: dict[str, str] = {}
        self._notify_tail_state = NotifyLogTailState()
        self._tmux_activity_state = TmuxPaneActivityState()
        self._cached_pane_models: dict[str, ObservedAgentModel] = {}
        self._cached_pane_texts: dict[str, str] = {}
        self._cached_tmux_writes: dict[str, datetime] = {}
        self._cached_tmux_titles: dict[str, str] = {}
        self._cached_live_tmux: set[str] = set()
        self._cached_tmux_starts: dict[str, datetime] = {}

    def get_status(self, note_id: str) -> AgentRunStatus | None:
        """Return the latest snapshot for one in-progress note id."""
        normalized = (note_id or "").strip()
        if not normalized:
            return None
        with self._lock:
            return self._statuses.get(normalized)

    def snapshot_prefixes(self) -> dict[str, str]:
        """Return rendered prefix strings keyed by note id (test/diagnostic aid)."""
        with self._lock:
            return dict(self._prefix_snapshot)

    def get_attachable_session_id(self, note_id: str) -> str | None:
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

    def get_live_tmux_session(self, note_id: str) -> str | None:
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

    def get_review_sessions(self) -> list[ReviewSession]:
        """Return cached live coding sessions with exact worktree paths."""
        with self._lock:
            return list(self._review_sessions)

    def start(self) -> None:
        """Start the daemon poll thread."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(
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

    def stop(self) -> None:
        """Stop the daemon poll thread."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def poll_once(
        self,
        now: datetime | None = None,
        *,
        refresh_panes: bool = True,
    ) -> dict[str, AgentRunStatus]:
        """Refresh live ownership, review targets and statuses for one monitor cycle.

        Parameters: self - monitor instance; now - optional poll clock;
            refresh_panes - whether to refresh cached terminal observations.
        Returns: current note statuses keyed by note id.
        """
        print(f"self={object.__repr__(self)} now={now} refresh_panes={refresh_panes}")
        reference = now or datetime.now(timezone.utc)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)
        state = self._read_state()
        registry = self._read_registry()
        all_agents = all_tracker_agents(state)
        handoff_notes = self._read_handoff_notes() if self._read_handoff_notes else []
        registry_linked = registry_rows_with_phrase_automation_link(registry)
        tmux_sessions = list_acc_tmux_sessions(self._list_tmux)
        live_tmux = set(tmux_sessions)
        tmux_starts = self._resolve_tmux_session_starts(live_tmux)
        refresh_panes = refresh_panes or live_tmux != self._cached_live_tmux
        pane_models: dict[str, ObservedAgentModel] = {}
        pane_texts: dict[str, str] = {}

        def _observe_pane(session_name: str, pane_text: str) -> None:
            """Cache a captured pane and its observed model.

            Parameters: session_name - exact tmux pane identity; pane_text - captured output.
            Returns: None.
            """
            print(f"session_name={session_name} pane_text=<private>")
            pane_texts[session_name] = pane_text
            kind = session_kind_from_tmux_name(session_name)
            observed = observe_agent_model(kind, pane_text)
            if observed is not None:
                pane_models[session_name] = observed
            print(None)

        if refresh_panes:
            tmux_writes = update_tmux_pane_activity(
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
        review_sessions = build_review_sessions(
            all_agents,
            registry=registry,
            tmux_sessions=tmux_sessions,
            resolve_project_path=self._review_worktree_resolver.resolve,
            in_progress_note_ids={item.note_id for item in handoff_notes},
            tmux_titles=tmux_titles,
            note_session_ids=note_session_ids,
        )
        snapshot = read_published_snapshot(published_snapshot_path(self._state_dir))
        scopes = self._review_worktree_scopes(snapshot)
        review_sessions = [
            replace(session, review_worktrees=scopes.get(session.tmux_name, ()))
            for session in review_sessions
        ]
        with self._lock:
            self._review_sessions = review_sessions
        if self.review_sessions_ready is not None:
            self.review_sessions_ready.set()
        ingest_attention_from_notify_logs(
            all_agents,
            state=self._notify_tail_state,
            now=reference,
            pulses_path=default_pulses_path(self._state_dir),
            ttl_seconds=self._attention_ttl_seconds,
        )
        attention_pulses = latest_attention_pulse_at(
            now=reference,
            ttl_seconds=self._attention_ttl_seconds,
            pulses_path=default_pulses_path(self._state_dir),
        )
        local_mapped = map_tracker_agents_to_note_statuses(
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
        published = load_published_note_statuses(
            state_dir=self._state_dir,
            now=now,
        )
        published = self._published_with_grace(published, now=now)
        with self._lock:
            session_by_note = dict(self._live_tmux_by_note)
        mapped = merge_published_statuses(
            local_mapped, published, session_by_note=session_by_note
        )
        # Sticky phases survive reboots/reloads: remember the terminal phase and
        # any unsent draft while the pane is alive, then replay it onto runs
        # whose tmux session is gone so a DONE note does not fall back to blank.
        mapped = self._apply_phase_memory(mapped, pane_texts=pane_texts, now=reference)
        changed = self._apply_snapshot(mapped, reference)
        if self.terminal_store is not None and refresh_panes:
            if self._terminal_recovery is None:
                self._terminal_recovery = TerminalRecovery()
            recovered = self._terminal_recovery.observe(
                self.terminal_store, snapshot, live_tmux if tmux_titles is not None else None,
                registry, set(session_by_note),
                now or datetime.now(timezone.utc),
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

    @staticmethod
    def _review_worktree_scopes(snapshot: dict) -> dict[str, tuple[str, ...]]:
        """Index current edit scope only by exact tmux session identity.

        Parameters: snapshot - published ACC status.
        Returns: edited checkout paths for each unique live terminal.
        """
        print(f"snapshot={object.__repr__(snapshot)}")
        scopes = {}
        duplicates = set()
        if snapshot_is_fresh(snapshot):
            for row in snapshot.get("entries", ()):
                name = row.get("tmux_name") if isinstance(row, dict) else None
                if isinstance(name, str) and name:
                    if name in scopes:
                        duplicates.add(name)
                    scopes[name] = edited_worktrees(row)
        result = {name: paths for name, paths in scopes.items() if name not in duplicates}
        print(result)
        return result

    def _published_with_grace(
        self,
        published: dict[str, AgentRunStatus],
        *,
        now: datetime | None,
    ) -> dict[str, AgentRunStatus]:
        """Retain ACC's last note ownership through a short snapshot gap.

        Args:
            published: Fresh statuses returned by the ACC snapshot reader.
            now: Injected poll clock, or None for the current wall clock.

        Returns:
            Fresh statuses, a briefly retained prior set, or the empty input
            once the publication gap exceeds the grace interval.
        """
        reference = now or datetime.now(timezone.utc)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)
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
            if 0 <= gap_seconds <= PUBLISHED_STATUS_GRACE_SECONDS:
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

    def _apply_phase_memory(
        self,
        mapped: dict[str, AgentRunStatus],
        *,
        pane_texts: dict[str, str],
        now: datetime,
    ) -> dict[str, AgentRunStatus]:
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
            draft = live_text_box_draft_text(pane_text)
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

    def _sync_kitty_outlines(self, mapped: dict[str, AgentRunStatus]) -> None:
        """No-op: ACC owns outline apply I/O (kept for call-site compatibility).

        Args:
            mapped: Latest note_id → status snapshot from this poll cycle
                (unused; retained so signatures stay stable for tests/hooks).
        """
        del mapped  # ACC publishes status + applies outlines; PA only consumes.

    def _working_sessions(
        self,
        tmux_writes: Mapping[str, datetime],
        reference: datetime,
    ) -> set[str]:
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

    def _update_attachable_session_ids(
        self,
        agents: list[dict[str, Any]],
        registry: list[dict[str, Any]],
        registry_linked: list[dict[str, Any]],
        live_tmux: set[str],
        *,
        handoff_notes: list[HandoffNote] | None = None,
        tmux_titles: dict[str, str] | None = None,
        tmux_models: dict[str, ObservedAgentModel] | None = None,
    ) -> bool:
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
        selected_direct, ambiguous_direct = select_direct_registry_entries_by_note_id(
            registry_linked,
            agents=agents,
            live_tmux=live_tmux,
        )
        direct_candidate_counts: dict[str, int] = {}
        for entry in registry_linked:
            note_id, _notes_file = phrase_automation_link_from_registry(entry)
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
            phrase_automation_link_from_registry(entry)[0]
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
        for note_id, entry in titled_registry_entries_by_note_id(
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
                aliases=dict(sorted(recovered_aliases.items())[:_IDENTITY_LOG_LIMIT]),
            )
            self._recovered_session_aliases = recovered_aliases
        for agent in agents:
            note_id, _notes_file = phrase_automation_link_from_agent(agent)
            if not note_id or note_id in attachable or note_id in direct_note_ids:
                continue
            session = resolve_tmux_session_for_agent(
                agent,
                registry,
                note_tmux=note_tmux_for_agent(agent, tmux_by_note),
                live_tmux=live_tmux,
            )
            session_id = session_id_by_tmux.get(session or "")
            if not session_id:
                session_id = self._registry_session_id_for_agent(agent, registry)
            if session_id:
                attachable[note_id] = session_id
                if session in live_tmux:
                    live_tmux_by_note[note_id] = session
        contested_claims = contested_handoff_note_ids(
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
                        )[:_IDENTITY_LOG_LIMIT]
                    },
                )
        for note_id, agent in active_handoff_agents_by_note_id(
            agents,
            list(handoff_notes or []),
            tmux_sessions=live_tmux,
            registry_tmux_by_note=tmux_by_note,
        ).items():
            if note_id in attachable or note_id in direct_note_ids:
                continue
            session = resolve_tmux_session_for_agent(
                agent,
                registry,
                note_tmux=note_tmux_for_agent(agent, tmux_by_note),
                live_tmux=live_tmux,
            )
            session_id = session_id_by_tmux.get(session or "")
            if not session_id:
                session_id = self._registry_session_id_for_agent(agent, registry)
            if session_id:
                attachable[note_id] = session_id
                if session in live_tmux:
                    live_tmux_by_note[note_id] = session
        for note_id, entry in attachable_registry_entries_by_note_id(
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
                list(sorted(resolved_duplicates.items()))[:_IDENTITY_LOG_LIMIT]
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
                list(sorted(ambiguous_direct.items()))[:_IDENTITY_LOG_LIMIT]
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
                        sessions=sorted(shared_sessions)[:_IDENTITY_LOG_LIMIT],
                        note_ids=sorted(
                            note_id
                            for note_id, tmux_name in live_tmux_by_note.items()
                            if tmux_name in shared_sessions
                        )[:_IDENTITY_LOG_LIMIT],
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

    def _update_live_models(
        self,
        live_tmux_by_note: dict[str, str],
        tmux_models: dict[str, ObservedAgentModel],
    ) -> bool:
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

    def get_live_title(self, note_id: str) -> str | None:
        """Return the cached generated Kitty title for a live note session."""
        normalized = (note_id or "").strip()
        if not normalized:
            return None
        with self._lock:
            return self._live_titles_by_note.get(normalized)

    def note_ids_for_window_title(self, title: str) -> list[str]:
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

    def get_live_model(self, note_id: str) -> str | None:
        """Return the cached canonical model reported by a linked live pane."""
        normalized = (note_id or "").strip()
        if not normalized:
            return None
        with self._lock:
            return self._live_models_by_note.get(normalized)

    def _resolve_tmux_session_starts(self, live_tmux: set[str]) -> dict[str, datetime]:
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

    def _read_live_tmux_window_titles(self) -> dict[str, str] | None:
        """Probe generated titles without stopping monitor polling on failure."""
        try:
            return self._list_tmux_window_titles()
        except Exception as error:  # pragma: no cover - defensive worker boundary
            self.logger.warn("agent_monitor/runner.py:live_title_probe_failed", error=str(error))
            return None

    @staticmethod
    def _registry_session_id_for_agent(
        agent: dict[str, Any],
        registry: list[dict[str, Any]],
    ) -> str:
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

    def _run(self) -> None:
        next_pane_poll = 0.0
        while not self._stop.is_set():
            try:
                now = time.monotonic()
                refresh_panes = now >= next_pane_poll
                self.poll_once(refresh_panes=refresh_panes)
                if refresh_panes:
                    next_pane_poll = time.monotonic() + self._pane_poll_seconds
            except Exception as error:  # pragma: no cover - defensive worker boundary
                if self.logger is not None:
                    self.logger.error("agent_monitor/runner.py:poll_failed", error=str(error))
            self._stop.wait(self._poll_seconds)

    def _apply_snapshot(
        self,
        mapped: dict[str, AgentRunStatus],
        now: datetime,
    ) -> bool:
        prefixes = {
            note_id: format_agent_status_prefix(status, now=now)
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
