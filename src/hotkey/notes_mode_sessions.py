"""Session opening, chat handoff, and instasend for the notes overlay.

Owns the session-window resolution used when reopening in-progress notes, the
bulk "open all"/"open missing" flows, the chat handoff prompt run, alt-enter
instasend, and teardown of a note's linked tmux session.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..notes.chat_handoff import (
    ACC_TRANSFER_SOURCE_TMUX_ENV,
    build_handoff_prompt,
)
from ..notes.notes_store import (
    NoteEntry,
)
from ..notes.session_open_batch import (
    build_session_open_jobs,
)
from ..notes.kitty_outline import (
    resolve_kitty_targets_for_tmux,
)
from ..notes.workspace_runtime import (
    close_tmux_attached_window,
)
from .notes_mode_constants import (
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    RouteDecision,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    pass


class NotesSessionsMixin:
    """Session launch/handoff behaviour mixed into ``NotesModeController``."""

    def _entry_has_resolvable_repo(self, entry: NoteEntry | None) -> bool:
        """Return True when the note is tagged with a project that has a repo path.

        Used as the pre-promote gate for single- and multi-note agent send:
        notes without a project, or whose project has no ``path``, must not
        move into ``in_progress_notes`` until a repository is assigned.

        Args:
            entry: Note to inspect, or ``None``.

        Returns:
            True when ``entry.project`` resolves to a project with a non-empty
            tagged repository path.
        """
        if entry is None or not entry.project:
            return False
        project = next(
            (p for p in self.store.read_projects() if p.id == entry.project),
            None,
        )
        return project is not None and bool(project.path)

    def _resolve_session_window(self, note_id: str, tmux_name: str | None) -> int:
        """Return the X11 window id of a live session's Kitty window, or ``0``.

        Resolves through :func:`resolve_kitty_targets_for_tmux`, which reads the
        attached tmux client environments to find the owning Kitty OS window.
        A ``0`` result means the session is not currently shown in any window
        (or resolution failed), so the caller should launch a fresh attach.

        Args:
            note_id: In-progress note id whose session is being resolved.
            tmux_name: Live ``acc-*`` tmux session name, or ``None`` when the
                agent is not running (never has an on-screen window).
        """
        if not tmux_name:
            return 0
        try:
            targets = resolve_kitty_targets_for_tmux({note_id: tmux_name})
        except Exception as error:  # pragma: no cover - defensive probe boundary
            if self.logger is not None:
                self.logger.warn(
                    "notes_mode.py:session_window_resolve_failed",
                    note_id=note_id,
                    tmux=tmux_name,
                    error=str(error),
                )
            return 0
        for target in targets:
            if target.platform_window_id:
                return int(target.platform_window_id)
        return 0

    def _open_all_in_progress_sessions(self) -> RouteDecision:
        """Open every attachable in-progress session (Ctrl+Shift+R).

        Gathers the attach parameters for each in-progress note on the hotkey
        thread (cheap cached lookups), then hands the batch to the session-open
        worker. The worker processes them serially through the same placement
        path as an individual Enter reopen, preventing workspace switches from
        racing each other while every Kitty window is restored to its project's
        configured workspace.

        Returns:
            A swallowing route decision that keeps the browse list on screen.
        """
        provider = self._agent_session_provider
        if provider is None:
            return False, None, None
        tmux_provider = self._live_tmux_provider
        jobs: list[tuple[str, str, str | None, str, dict[str, str] | None]] = []
        benched_skipped = 0
        for entry in self.in_progress_entries:
            # Benched notes are never launched, even while F7 has them revealed
            # on screen — the bench is exactly the "not right now" pile.
            if entry.benched:
                benched_skipped += 1
                continue
            session_id = provider(entry.id)
            if not session_id:
                continue
            tmux_name = tmux_provider(entry.id) if tmux_provider is not None else None
            path = self._resolve_agent_path_for_note(entry) or self.projects_root
            env = self._workspace_env_for_entry(entry, None)
            jobs.append((entry.id, session_id, tmux_name, path, env))
        if not jobs:
            self.log_entry(
                "notes_mode.py:open_all_in_progress_none",
                benched_skipped=benched_skipped,
            )
            return False, None, None
        self.log_entry(
            "notes_mode.py:open_all_in_progress_dispatch",
            count=len(jobs),
            benched_skipped=benched_skipped,
        )
        self._session_open_thread_runner(
            lambda: self._open_in_progress_session_jobs(jobs)
        )
        return False, None, None

    def _open_in_progress_session_jobs(
        self,
        jobs: list[tuple[str, str, str | None, str, dict[str, str] | None]],
    ) -> None:
        """Open in-progress sessions in batches without selecting their workspaces.

        Runs on the session-open worker thread. The captured tuples are parsed
        into placement-resolved jobs and handed to the shared batch launcher,
        which places existing and newly opened windows in the background. Groups
        retain their interleaved wait, but never select a destination workspace
        or activate a terminal. Single-session opening remains interactive.

        Args:
            jobs: ``(note_id, session_id, tmux_name, path, env)`` tuples built
                on the hotkey thread.
        """
        parsed = build_session_open_jobs(
            jobs, on_invalid=self._log_invalid_placement
        )
        self.log_entry(
            "notes_mode.py:open_in_progress_jobs_start",
            count=len(parsed),
        )
        self._launch_session_batches(parsed, background=True)
        self.log_entry(
            "notes_mode.py:open_in_progress_jobs_done",
            count=len(parsed),
        )

    def _run_chat_handoff(
        self,
        note_id: str,
        note_text: str,
        session_id: str,
        repo_path: str,
        cli: str,
        model_flag: str | None,
        effort_flag: str | None,
        extra_context: str = "",
    ) -> None:
        """Capture the chat, create the worktree, and launch the new agent.

        Runs on a background thread started by :meth:`_handoff_chat_to_agent`;
        every step here may block on subprocesses. When the transcript cannot
        be captured the handoff is abandoned (logged, nothing launched); when
        the worktree cannot be created the agent falls back to launching in
        the project repo itself.

        Args:
            note_id: Stable id of the handed-off in-progress note (logging).
            note_text: The note's task text, appended to the prompt.
            session_id: tmux session name of the running source agent.
            repo_path: The note's project repository (worktree base / cwd
                fallback).
            cli: Launcher executable stored on the note (ca, cca, oa, ...).
            model_flag: Resolved model flag for ``cli``, or ``None``.
            effort_flag: Resolved effort flag for ``cli``, or ``None``.
            extra_context: Optional guidance typed in the receiving-agent picker.
        """
        entry = self._entry_by_id(note_id)
        night_mode = entry.night_mode if entry is not None else False
        transcript = self._chat_capturer(session_id)
        if not transcript:
            self.log_entry(
                "notes_mode.py:chat_handoff_failed",
                note_id=note_id,
                session_id=session_id,
                reason="no_transcript",
            )
            return
        worktree = self._handoff_worktree_factory(repo_path)
        cwd = worktree or repo_path
        transcript_path = self._handoff_transcript_writer(cwd, transcript)
        if not transcript_path:
            self.log_entry(
                "notes_mode.py:chat_handoff_failed",
                note_id=note_id,
                session_id=session_id,
                reason="transcript_write_failed",
            )
            return
        prompt = build_handoff_prompt(
            note_text,
            transcript_path,
            extra_context=extra_context,
            night_mode=night_mode,
        )
        argv = self._build_agent_argv(cli, model_flag, effort_flag, prompt)
        try:
            self.agent_launcher(
                argv,
                cwd,
                self._workspace_env_for_entry(
                    self._entry_by_id(note_id),
                    {ACC_TRANSFER_SOURCE_TMUX_ENV: session_id},
                ),
            )
        except Exception as error:  # pragma: no cover - defensive launcher boundary
            if self.logger is not None:
                self.logger.error(
                    "notes_mode.py:chat_handoff_launch_failed",
                    note_id=note_id,
                    error=str(error),
                )
            return
        self._mark_note_transferred(note_id)
        self.log_entry(
            "notes_mode.py:chat_handoff_launched",
            note_id=note_id,
            cwd=cwd,
            worktree=bool(worktree),
            harness=cli,
        )

    def _clear_handoff_state(self) -> None:
        """Forget any pending Ctrl+Alt+Enter chat handoff selection."""
        self._handoff_session_id = None
        self._handoff_note_id = None
        self._handoff_repo_path = None
        self._handoff_editor.reset()

    def _alt_enter_instasend(self) -> RouteDecision:
        """Send an in-progress note straight to its stored agent config.

        The note's stored harness/model/effort resolve to launcher flags and the
        agent launches in the note's project repo (or the projects root when
        untagged). The in-progress linkage env vars follow so the launch is
        tied back to this note. Returns to the browse list afterwards.

        Returns:
            A route decision swallowing the key, back in the browse list.
        """
        entry = self._entry_at_unified_index(min(self.cursor, max(len(self.notes) - 1, 0)))
        if entry is None or not entry.agent_harness:
            return self._enter_agent_menu()
        self._instasend_entry(entry)
        self.log_entry(
            "notes_mode.py__alt_enter_instasend",
            note_id=entry.id,
            harness=entry.agent_harness,
            model=entry.agent_model,
            effort=entry.agent_effort,
        )
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None

    def _instasend_entry(
        self, entry: NoteEntry, prompt_text: str | None = None
    ) -> None:
        """Launch one note's stored agent config without opening any menu.

        The note's harness/model/effort resolve to launcher flags and the
        agent starts in the note's project repo (or the projects root when
        untagged), with the in-progress linkage env vars tied to this note.

        Parameters: self - controller; entry - note with agent settings; prompt_text - optional replacement prompt.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} entry={entry} prompt_text={prompt_text}")
        cli = entry.agent_harness or ""
        model_flag = self._agent_model_flag_for(cli, entry.agent_model)
        effort_flag = self._agent_effort_flag_for(cli, entry.agent_effort, entry.agent_model)
        extra_env = {
            PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: entry.id,
            PHRASE_AUTOMATION_NOTES_FILE_ENV: str(self.in_progress_store.path),
        }
        self._launch_agent_now(
            cli,
            model_flag,
            effort_flag,
            entry.text if prompt_text is None else prompt_text,
            self._resolve_agent_path_for_note(entry),
            extra_env=extra_env,
            entry=entry,
        )
        print(None)

    def _deactivate_linked_session(self, note_id: str) -> None:
        """Queue deactivation of the ACC session linked to a completed note.

        Off-thread: kills the linked tmux session and closes the specific
        Kitty OS window that was attached to it (see
        :func:`deactivate_session_by_id`). Missing window identity soft-fails.
        """
        provider = self._agent_session_provider
        session_id = provider(note_id) if provider is not None else None
        if not session_id:
            return
        self.log_entry(
            "notes_mode.py:queue_session_cleanup",
            note_id=note_id,
            session_id=session_id,
        )
        self._session_cleanup_thread_runner(
            lambda: self._session_cleanup(session_id)
        )

    def _close_benched_window(self, note_id: str, tmux_name: str) -> None:
        """Queue a benched task's Kitty-window close without tmux teardown.

        The live tmux name is captured from the monitor's cached snapshot on
        the hotkey thread; resolving the platform window and calling xdotool
        happen on the dedicated worker so input forwarding never waits on the
        desktop. The session itself remains available for a later reopen.

        Args:
            note_id: Stable id of the benched note for log context.
            tmux_name: Live tmux session attached to the window being closed.
        """
        name = (tmux_name or "").strip()
        if not name:
            return
        self.log_entry(
            "notes_mode.py:queue_bench_window_close",
            note_id=note_id,
            tmux_name=name,
        )
        self._bench_window_close_thread_runner(
            lambda: close_tmux_attached_window(
                name,
                logger=self.logger,
                note_id=note_id,
            )
        )
