"""Agent monitor providers, status prefixes/badges, and external-edit completion.

Mixin for NotesModeController: registers the provider callbacks supplied by the
background agent monitor, renders agent status prefixes/titles/badges for note
entries, and drains pending external (VS Code) edit completions.
"""

from __future__ import annotations

import sys
import threading

from collections.abc import (
    Callable,
)
from datetime import (
    datetime,
    timezone,
)
from ..notes.external_editor import (
    VSCODE_MISSING_MESSAGE,
)
from ..agent_monitor.status import (
    AgentRunStatus,
)
from ..agent_monitor.status_prefix import (
    GOAL_TIMER_PHASE_KEY,
    QUEUED_RESET_PHASE_KEY,
    format_agent_status_badge,
    format_agent_status_badge_parts,
    format_agent_status_prefix,
)
from ..notes.agent_title import (
    sanitize_agent_title,
)
from ..notes.notes_store import (
    NoteEntry,
)
from ..overlay.notes_display import (
    build_agent_badge,
)
from .notes_mode_constants import (
    EXTERNAL_EDIT_PERSIST_FAILED,
    RouteDecision,
    _EXTERNAL_EDIT_PENDING,
)


class NotesAgentMonitorMixin:
    """Agent-monitor provider wiring and external-edit completion draining."""

    def set_external_edit_wakeup(self, wakeup: Callable[[], None] | None) -> None:
        """Register a callback that wakes the hotkey thread when VS Code closes.

        The interceptor uses this to apply the edit and call :meth:`reset` on
        the same thread that handles Esc, so the overlay reliably hides.
        """
        self._external_edit_wakeup = wakeup

    def set_agent_status_provider(
        self,
        provider: Callable[[str], AgentRunStatus | None] | None,
    ) -> None:
        """Register a callable returning live agent-run status for one note id."""
        self._agent_status_provider = provider

    def set_focused_note_id_provider(
        self, provider: Callable[[], str | None] | None
    ) -> None:
        """Register the cached In Progress note linked to the focused window."""
        self._focused_note_id_provider = provider

    def _focus_note_for_current_window(self) -> bool:
        """Select the active-list row linked to the focused window, if present.

        When the runtime focus provider has no matching In Progress note, the
        browse cursor returns to the list top. Controllers without a provider
        retain their existing caller-selected starting position.

        Returns:
            True when a focused note was found and selected.
        """
        provider = self._focused_note_id_provider
        if provider is None:
            return False
        note_id = provider()
        if not note_id or not self._focus_note_id(note_id):
            self.cursor = 0
            return False
        self.logger.info(
            "notes_mode.py_focused_note_selected",
            note_id=note_id,
            cursor=self.cursor,
        )
        return True

    def request_focused_note_refresh(self) -> None:
        """Queue a notes repaint after the background focus mapping changes."""
        self._focused_note_refresh_pending = True
        wakeup = self._external_edit_wakeup
        if wakeup is not None:
            wakeup()

    def drain_focused_note_refresh(self) -> None:
        """Repaint the active notes list on the hotkey thread when focus changes."""
        if not self._focused_note_refresh_pending:
            return
        self._focused_note_refresh_pending = False
        if not self.active or self.mode != "view" or self.list_kind != "active":
            return
        self._focus_note_for_current_window()
        self.overlay.update(self._render_view())

    def set_agent_title_provider(self, provider: Callable[[str], str | None] | None) -> None:
        """Register the cached AI-generated title for an in-progress row."""
        self._agent_title_provider = provider

    def set_agent_model_provider(self, provider: Callable[[str], str | None] | None) -> None:
        """Register cached live Claude/Codex model ids for browse-row badges."""
        self._agent_model_provider = provider

    def set_agent_session_provider(
        self,
        provider: Callable[[str], str | None] | None,
    ) -> None:
        """Register a cached attachable ACC session lookup for one note id.

        The background agent monitor supplies the provider, so pressing Enter
        never reads the session registry or invokes tmux on the evdev thread.
        """
        self._agent_session_provider = provider

    def set_review_session_provider(self, provider: Callable[[], object] | None) -> None:
        """Register the cached live-session snapshot used for behind-badges.

        The monitor publishes one record per tracked coding session, each
        carrying the note it was launched from and the *exact* checkout the
        agent is running in. That is the only linkage between a note and a
        worktree the user never assigned by hand, so the In Progress
        behind-master badge reads it to find a row's checkout. Like the other
        monitor providers this is a cached snapshot read, safe to call from the
        grabbed hotkey thread.
        """
        self._review_session_provider = provider

    def set_live_tmux_provider(
        self,
        provider: Callable[[str], str | None] | None,
    ) -> None:
        """Register a cached live ``acc-*`` tmux lookup for one note id.

        The background agent monitor supplies the provider. A non-empty result
        means the note's agent is running, so Enter resolves and focuses its
        existing Kitty window instead of attaching a second one. The lookup is
        a cached dict read, safe on the evdev thread; the window resolution it
        enables runs off-thread.
        """
        self._live_tmux_provider = provider

    def set_session_cleanup(
        self,
        cleanup: Callable[[str], bool],
        *,
        thread_runner: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Replace the done-time ACC session cleanup hook.

        Args:
            cleanup: Callable receiving the cached ACC session id.
            thread_runner: Optional worker launcher used to keep cleanup I/O
                away from the hotkey thread; omitted means the existing runner.
        """
        self._session_cleanup = cleanup
        if thread_runner is not None:
            self._session_cleanup_thread_runner = thread_runner

    def request_agent_monitor_refresh(self) -> None:
        """Queue a browse overlay refresh on the hotkey thread (monitor callback)."""
        self._agent_monitor_refresh_pending = True
        wakeup = self._external_edit_wakeup
        if wakeup is not None:
            wakeup()

    def drain_agent_monitor_refresh(self) -> None:
        """Re-render the browse overlay when linked agent prefixes changed."""
        if not self._agent_monitor_refresh_pending:
            return
        self._agent_monitor_refresh_pending = False
        if not self.active or self.mode != "view" or self.list_kind != "active":
            return
        self._apply_agent_prefix_overlay_refresh()

    def _apply_agent_prefix_overlay_refresh(self) -> None:
        """Refresh live badges and reload the active lists only for document changes.

        Parameters: self - Notes controller.
        Returns: None.
        """
        # The monitor ticks even when only the elapsed time has changed.
        # Only the standard shared document can cover all four collections
        # with one stat. Keep the full refresh for separate stores.
        token = self._project_completion_file_token_value()
        reload_lists = (
            token is None
            or token != getattr(self, "_active_lists_file_token", None)
            or any(
                store is not None and store.path != self.store.path
                for store in (self.in_progress_store, self.scheduled_store, self.blocked_store)
            )
        )
        if reload_lists:
            self._reload_preserving_selection()
        prefixes = self._current_agent_prefix_snapshot()
        if not reload_lists and prefixes == self._agent_monitor_prefix_snapshot:
            return
        self._agent_monitor_prefix_snapshot = prefixes
        self.overlay.update(self._render_view(reuse_footer=True))

    def _current_agent_prefix_snapshot(self) -> dict[str, str]:
        """Return rendered agent-status prefixes for visible rows."""
        now = datetime.now(timezone.utc)
        snapshot: dict[str, str] = {}
        for entry in self.in_progress_entries:
            prefix = self._agent_status_prefix_for_entry(entry, now=now)
            title = self._agent_title_for_entry(entry)
            model = self._live_agent_model_for_entry(entry)
            if prefix or title or model:
                snapshot[entry.id] = f"{prefix}{title}model:{model or ''}"
        return snapshot

    def _agent_status_prefix_for_entry(self, entry: NoteEntry | None, *, now: datetime | None = None) -> str:
        """Return the bracketed agent prefix for one in-progress note row."""
        if entry is None:
            return ""
        provider = self._agent_status_provider
        if provider is None:
            return ""
        status = provider(entry.id)
        return format_agent_status_prefix(status, now=now or datetime.now(timezone.utc))

    def _agent_title_for_entry(self, entry: NoteEntry | None) -> str:
        """Return sanitized AI-generated task text for an in-progress row.

        The terminal monitor supplies the title from the linked live session;
        when no live title exists (reboot, dead session) the summary persisted
        on the note itself (``agent_task``) is rendered instead, so the AI
        description never disappears.

        Titles arrive in one of two shapes (handled by
        :func:`sanitize_agent_title`):

        - Legacy ``prompt · Project · branch``: everything after the first
          `` · `` is dropped so only the AI summary remains.
        - Current ``ai - project - worktree`` (ACC ``build_window_title``,
          shared by every harness): project is dropped; a real linked
          worktree basename is kept as ``ai - worktree``; main checkout
          (``no worktree`` placeholder or worktree == project) shows the
          AI summary only.
        """
        if entry is None:
            return ""
        raw = ""
        if self._agent_title_provider is not None:
            raw = str(self._agent_title_provider(entry.id) or "")
        if not raw.strip():
            raw = str(entry.agent_task or "")
        title = sanitize_agent_title(raw)
        # Decision log for shape acceptance / main vs linked. Debug only:
        # this runs on every notes render and must not spam INFO.
        if raw.strip() and title != " ".join(
            "".join(c for c in raw if c.isprintable()).split()
        ).removeprefix("🪟").strip()[:255]:
            self.logger.debug(
                "notes_mode.py:sanitize_agent_title",
                raw_len=len(raw),
                display=title[:80],
            )
        return title

    def _missing_console(self, note_id: str) -> bool:
        """Check the background monitor's cached links without probing tmux on the input thread.
        Parameters: self - Notes controller, note_id - synced task identity.
        Returns: whether the monitor found neither an attachable console nor a live pane.
        """
        print(f"self={object.__repr__(self)} note_id={note_id}", file=sys.stderr)
        session = getattr(self, "_agent_session_provider", None)
        live = getattr(self, "_live_tmux_provider", None)
        missing = session is not None and not session(note_id) and not (live and live(note_id))
        print(missing, file=sys.stderr)
        return missing

    def _agent_status_badge_for_entry(self, entry: NoteEntry | None) -> str:
        """Return the marker-encoded, phase-colored agent badge for one row.

        The notes-list status badge is encoded via :func:`build_agent_badge`
        so the overlay renders it as a bold colored span instead of plain
        bracketed text. A visible running clock suppresses its last-activity
        age; transferred notes prefer a TRANSFERRED (light red) badge over
        DONE/DRAFT/STOPPED. An active ``/goal`` colors the run timer purple.
        Parameters: self - Notes controller, entry - private in-progress row or None.
        Returns: encoded status or missing-console warning, otherwise an empty string.
        """
        print(f"self={object.__repr__(self)} entry={object.__repr__(entry)}", file=sys.stderr)
        if entry is None:
            print("", file=sys.stderr)
            return ""
        provider = self._agent_status_provider
        transferred = bool(getattr(entry, "agent_transferred", False))
        status = provider(entry.id) if provider is not None else None
        if status is None and self._missing_console(entry.id):
            result = build_agent_badge("! SYNC", "ATTN") + " "
            print(result, file=sys.stderr)
            return result
        parts = format_agent_status_badge_parts(
            status,
            now=datetime.now(timezone.utc),
            transferred=transferred,
        )
        if parts is None:
            print("", file=sys.stderr)
            return ""
        timer, body, phase = parts
        if (
            timer
            and status is not None
            and status.queued_reset_at is None
            and phase == "RUNNING"
        ):
            # A live run clock already tells the user this task is in progress;
            # a separate last-activity age makes the same row look stale.
            timer_phase = GOAL_TIMER_PHASE_KEY if status.goal_active else phase
            result = build_agent_badge(timer, timer_phase) + " "
            print(result, file=sys.stderr)
            return result
        if timer and status is not None and status.queued_reset_at is not None:
            result = (
                build_agent_badge(timer, QUEUED_RESET_PHASE_KEY)
                + " " + build_agent_badge(body, phase) + " "
            )
            print(result, file=sys.stderr)
            return result
        if timer and status is not None and status.goal_active:
            # Goal-driven run: the timer gets its own purple span, the phase
            # word keeps the phase color. Same text, two colors.
            result = (
                build_agent_badge(timer, GOAL_TIMER_PHASE_KEY)
                + " "
                + build_agent_badge(body, phase)
                + " "
            )
            print(result, file=sys.stderr)
            return result
        text = f"{timer} {body}" if timer else body
        result = build_agent_badge(text, phase) + " "
        print(result, file=sys.stderr)
        return result

    def drain_external_edit_completion(self) -> None:
        """Apply a finished VS Code edit and close notes on the hotkey thread."""
        if self._external_edit_result is _EXTERNAL_EDIT_PENDING:
            return
        updated = self._external_edit_result
        self._external_edit_result = _EXTERNAL_EDIT_PENDING
        context = self._external_edit_context
        if context is None:
            self._external_edit_in_progress = False
            return
        is_history = bool(context["is_history"])
        source = context["source"]
        note_id = str(context["note_id"])
        try:
            if updated is None:
                self._restore_browse_after_external_edit_failure()
                self.overlay.update(
                    f"⚠ {VSCODE_MISSING_MESSAGE}\n" + self._render_view()
                )
                return
            saved = source.update_text_by_id(
                note_id, updated, multiline=True
            )
            if saved is None:
                self.logger.warn(
                    "notes_mode.py:external_edit_persist_failed",
                    note_id=note_id,
                )
                self._restore_browse_after_external_edit_failure()
                self.overlay.update(
                    f"⚠ {EXTERNAL_EDIT_PERSIST_FAILED}\n" + self._render_view()
                )
                return
            self.logger.info(
                "notes_mode.py:external_edit_close", active=self.active
            )
            # Identical to Esc in the main browse menu. Force teardown when the
            # user already Esc-closed while VS Code was open (``active`` False).
            if self._draft_pending:
                self.enter_compose(preserve=True)
            else:
                self.reset(force=True)
        finally:
            self._external_edit_in_progress = False
            self._external_edit_context = None

    def _external_edit_selected(self, is_history: bool) -> RouteDecision:
        """Open the selected note in VS Code and write the result back."""
        if not self.notes or self._external_edit_in_progress:
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        if is_history:
            source = self._aux_store()
            target = self.entries[index]
        else:
            section = self._cursor_section()
            source = self._store_for_section(section)
            target = self._entry_at_unified_index(index)
            if target is None:
                return False, None, None
        self._external_edit_in_progress = True
        self._external_edit_result = _EXTERNAL_EDIT_PENDING
        self._external_edit_context = {
            "is_history": is_history,
            "source": source,
            "note_id": target.id,
        }
        self._suspend_browse_for_external_edit()
        note_id = target.id
        note_text = target.text

        def _run() -> None:
            updated = self._external_editor(
                note_id,
                note_text,
                logger=self.logger,
            )
            self._external_edit_result = updated
            if self._external_edit_wakeup is not None:
                self._external_edit_wakeup()

        threading.Thread(
            target=_run,
            name="notes-external-edit",
            daemon=True,
        ).start()
        self.log_entry(
            "notes_mode.py__external_edit_selected",
            index=index,
            note_id=note_id,
            is_history=is_history,
        )
        return False, None, None
