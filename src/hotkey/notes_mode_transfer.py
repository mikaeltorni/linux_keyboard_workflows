"""Note transfer confirmation and project commit-log reading for the notes overlay.

Extracted from ``notes_mode.py``: the background commit-log reader (start,
drain, leave) and the transfer flow (confirm, mark transferred, leave).
"""

from __future__ import annotations

import threading

from datetime import (
    datetime,
    timezone,
)
from ..agent_monitor.status import (
    AgentRunStatus,
)
from ..notes.project_commits import (
    RecentCommitLog,
    list_recent_commits,
)
from .notes_mode_constants import (
    RouteDecision,
)


class NotesTransferMixin:
    """Transfer confirmation and project commit-log reading for ``notes_mode``."""

    def _start_commit_log_read(self) -> None:
        """Read the tagged checkout's log in a worker thread."""
        project_id = self._commit_log_project_id
        repo_path = self._commit_log_repo_path
        if not project_id or not repo_path:
            return
        self._commit_log_pending = True

        def _worker() -> None:
            log: RecentCommitLog | None = None
            error_text: str | None = None
            try:
                log = list_recent_commits(repo_path)
            except Exception as error:  # pragma: no cover - defensive
                error_text = str(error)
            with self._commit_log_lock:
                self._commit_log_result = (project_id, log, error_text)

        threading.Thread(
            target=_worker, name="notes-commit-log", daemon=True
        ).start()

    def _drain_commit_log(self) -> None:
        """Apply a finished commit-log read on the hotkey thread."""
        with self._commit_log_lock:
            result = self._commit_log_result
            self._commit_log_result = None
        if result is None:
            return
        project_id, log, error_text = result
        if project_id != self._commit_log_project_id:
            # The user already moved on to another project; drop the stale read.
            return
        self._commit_log_pending = False
        self._commit_log = log
        self._commit_log_cursor = 0
        if error_text:
            self._commit_log_message = f"git read failed: {error_text}"
            self.logger.warn(
                "notes_mode.py:commit_log_read_failed",
                project_id=project_id,
                error=error_text,
            )
        elif log is None:
            self._commit_log_message = "not a readable git checkout"
        else:
            self._commit_log_message = ""
        if self.mode == "commit_log":
            self.overlay.update(self._render_commit_log())

    def _leave_commit_log(self) -> RouteDecision:
        """Return from the commit log to the project menu."""
        self._commit_log_project_id = None
        self._commit_log = None
        self._commit_log_pending = False
        self._commit_log_message = ""
        self._projects = self.store.read_projects()
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
        return False, None, None

    def _confirm_transfer(self) -> RouteDecision:
        """Confirm transfer: assign worktree for todo, or launch for in-progress."""
        entry = self._entry_by_id(self._transfer_note_id or "")
        if entry is None or not self._worktree_choices:
            self._transfer_message = "select a worktree first"
            self.overlay.update(self._render_transfer())
            return False, None, None
        worktree = self._worktree_choices[self._worktree_cursor][0]
        section = self._transfer_section or self._cursor_section()
        free = self._transfer_editor.buffer
        # Always pin the worktree on the note.
        store = self._active_store_for_cursor()
        # Find index of note in active store for set_agent_worktree_at.
        try:
            entries = store.read_entries_sorted()
            sorted_index = next(
                (i for i, e in enumerate(entries) if e.id == entry.id), None
            )
        except Exception:
            sorted_index = None
        if sorted_index is not None:
            store.set_agent_worktree_at(sorted_index, worktree)
        if section != "in_progress":
            self.log_entry(
                "notes_mode.py__transfer_assign_only",
                note_id=entry.id,
                worktree=worktree,
                section=section,
            )
            self._reload_preserving_selection()
            return self._leave_transfer_mode()
        # In-progress: launch via ACC transfer on a background thread.
        # Never capture-pane or OpenRouter-compact on this hotkey path —
        # ACC ``transfer --compact`` owns both (chat_handoff / AGENTS.md).
        provider = self._agent_session_provider
        session_id = provider(entry.id) if provider is not None else None
        compact = self._transfer_compact
        # Hotkey-safe preflight only: empty free-text with no linked session
        # cannot produce a transcript later either. When a session is linked,
        # ACC captures and (if compact) compresses; refuse only if ACC is
        # known-missing and we would still need a transcript we cannot get.
        if not free.strip() and not session_id:
            reason = (
                "compact_unavailable_without_prompt"
                if compact
                else "empty_prompt_without_transcript"
            )
            self._transfer_message = f"launch refused: {reason}"
            self.overlay.update(self._render_transfer())
            return False, None, None
        note_id = entry.id
        note_text = entry.text
        harness = entry.agent_harness
        model = entry.agent_model
        effort = entry.agent_effort
        notes_file = (
            str(self.in_progress_store.path)
            if self.in_progress_store is not None
            else None
        )
        self.log_entry(
            "notes_mode.py__transfer_launch_started",
            note_id=note_id,
            worktree=worktree,
            compact=compact,
            session_id=session_id or "",
        )
        # Leave overlay before background work so the hotkey thread is free.
        leave = self._leave_transfer_mode()

        def _worker() -> None:
            self._run_transfer_launch(
                note_id=note_id,
                note_text=note_text,
                worktree=worktree,
                user_prompt=free,
                session_id=session_id,
                compact=compact,
                harness=harness,
                model=model,
                effort=effort,
                notes_file=notes_file,
            )

        runner = getattr(self, "_handoff_thread_runner", None)
        if runner is not None:
            runner(_worker)
        else:
            import threading

            threading.Thread(target=_worker, daemon=True).start()
        return leave

    def _mark_note_transferred(self, note_id: str) -> None:
        """Set agent_transferred on the in-progress note and sticky phase."""
        store = self.in_progress_store
        if store is None:
            return
        updated = store.set_agent_transferred_by_id(note_id, True)
        if updated is None:
            return
        memory = getattr(self, "_phase_memory", None)
        if memory is not None:
            try:
                from ..agent_monitor.status import AgentRunPhase, AgentRunStatus

                memory.record(
                    {
                        note_id: AgentRunStatus(
                            phase=AgentRunPhase.TRANSFERRED,
                            last_activity_at=datetime.now(timezone.utc),
                            run_token=f"transfer-{note_id}",
                        )
                    },
                    live_note_ids={note_id},
                    now=datetime.now(timezone.utc),
                )
            except Exception:  # pragma: no cover - best effort
                pass
        self.log_entry("notes_mode.py__mark_note_transferred", note_id=note_id)

    def _leave_transfer_mode(self) -> RouteDecision:
        """Return from transfer mode to the browse list."""
        self._transfer_note_id = None
        self._transfer_section = None
        self._transfer_message = None
        self._transfer_transcript_preview = None
        self._transfer_token_estimate = 0
        self._worktree_choices = []
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
