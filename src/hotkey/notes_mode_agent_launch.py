"""Agent launch, dispatch-prompt, and worktree-transfer flows for notes mode.

Split out of ``notes_mode.py`` so the controller no longer carries the whole
agent *launch* subsystem inline.  Where :mod:`notes_agent_launch` holds the
stateless prompt/environment helpers and
:mod:`notes_mode_agent_config` owns picking a model/effort/preset for a note,
:class:`NotesAgentLaunchMixin` owns what happens once a note is actually sent:
opening or focusing an agent session, the dispatch-prompt screen (skills,
row toggles, staging), chat handoff and retry launches, the worktree-transfer
launch with its fallback, sending marked or uncategorized notes to an agent,
building the launch argv/environment, and the status promotions
(todo -> in-progress, unblock -> todo) that accompany a send.

The mixin is meant to be combined into ``NotesModeController``; it relies on
controller state (``self._state``, ``self._store``, ``self._overlay``, the job
queue, and the interceptor wakeup) rather than owning a standalone component.
"""

from __future__ import annotations

import os
import re
import subprocess
import time

from collections.abc import (
    Iterable,
)
from ..notes.chat_handoff import (
    NIGHT_MODE_PROMPT_SUFFIX,
    append_night_mode_suffix,
    build_retry_prompt,
    strip_night_mode_suffix,
)
from ..notes.dispatch_skills import (
    skill_invocation,
)
from ..notes.worktree_transfer import (
    build_acc_transfer_argv,
    compact_transcript_text,
    estimate_transfer_tokens,
    invoke_acc_transfer,
    package_transcript_markdown,
    resolve_acc_binary,
    transfer_launch_allowed,
)
from ..notes import (
    uncategorized_send,
)
from .model_catalog import (
    model_launch_args,
)
from ..notes.notes_store import (
    NoteEntry,
)
from ..notes.session_open_batch import (
    SessionOpenJob,
    parse_placement,
    plan_workspace_batches,
)
from ..notes.workspace_monitor_placement import (
    activate_window,
    apply_workspace_monitor_placement,
    normalize_monitor,
    normalize_tile_mode,
    tile_window_group,
    tile_window_groups,
)
from ..notes.codex_accounts import available_codex_instance
from ..notes.session_monitors import restore_session_monitor_choices
from ..notes.primary_monitor import default_placement_monitor
from ..notes.workspace_runtime import (
    PHRASE_AUTOMATION_MONITOR_ENV,
    PHRASE_AUTOMATION_TILE_ENV,
    PHRASE_AUTOMATION_WORKSPACE_ENV,
    move_window_to_workspace,
    normalize_workspace,
    switch_to_workspace,
)
from .notes_mode_constants import (
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    RouteDecision,
    _join_hint_segments,
)
from .notes_repo_discovery import (
    is_under_shared_worktrees_store,
    resolve_default_project_checkout,
)
from .notes_agent_launch import (
    ACC_CODEX_INSTANCE_ENV,
    SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV,
    _dispatch_prompt_body,
    _prepend_dispatch_skills,
    _agent_startup_prompt,
    _wip_worktree_prompt,
    _worktree_agent_prompt,
)


class NotesAgentLaunchMixin:
    """Agent send/launch behavior mixed into :class:`NotesModeController`."""

    def _notify_agent_launch_failed(self, message: str) -> None:
        """Surface a terminal launch that never produced an agent window.

        Called from the terminal watchdog thread in
        :mod:`src.notes.workspace_runtime` when every emulator candidate died
        on startup (the kitty X ``BadAlloc`` crash that once swallowed a send
        silently). The note stays in In Progress, so the toast tells the user
        the prompt is still there and only the window was lost.

        Args:
            message: Human-readable failure description from the watchdog.
        """
        self.log_entry("notes_mode.py:agent_launch_failed", error=message)
        notifier = getattr(self, "workflow_notifier", None)
        if notifier is None or not hasattr(notifier, "present_corner_toast"):
            return
        body = f"⚠ {message}\nthe task is still in In Progress — send it again"
        try:
            notifier.present_corner_toast(body, corner="top-center", color="#a03030")
        except Exception as error:  # pragma: no cover - defensive toast boundary
            self.log_entry("notes_mode.py:agent_launch_failed_toast", error=str(error))

    def _open_agent_session(self, index: int) -> RouteDecision:
        """Open or restore the selected task's persisted ACC session.

        Args:
            index: Unified browse-list index of the selected in-progress task.

        Returns:
            A swallow decision. When no monitor-confirmed registry link exists,
            it is deliberately a no-op and the note is left untouched.
        """
        entry = self._entry_at_unified_index(index)
        provider = self._agent_session_provider
        session_id = provider(entry.id) if entry is not None and provider is not None else None
        if entry is None or not session_id:
            self.log_entry(
                "notes_mode.py:agent_session_attach_skipped",
                note_id=entry.id if entry is not None else None,
                reason="no_attachable_session",
            )
            return False, None, None
        path = self._resolve_agent_path_for_note(entry) or self.projects_root
        env = self._workspace_env_for_entry(entry, None)
        tmux_provider = self._live_tmux_provider
        tmux_name = tmux_provider(entry.id) if tmux_provider is not None else None
        note_id = entry.id
        # Window resolution and the attach/focus decision block on tmux, Kitty
        # remote control, and xdotool, so hand them to a worker thread and let
        # the § loop return at once (see AGENTS.md "Input / evdev safety").
        self.log_entry(
            "notes_mode.py:agent_session_open_dispatch",
            note_id=note_id,
            session_id=session_id,
            tmux=tmux_name or "",
        )
        self._session_open_thread_runner(
            lambda: self._focus_or_launch_session(
                note_id, session_id, tmux_name, path, env
            )
        )
        return False, None, None

    def _session_placement(
        self,
        note_id: str,
        env: dict[str, str] | None,
    ) -> tuple[int | None, int | None, str | None]:
        """Resolve a note's workspace/monitor/tile from its launch environment.

        Args:
            note_id: In-progress note id, used for log context.
            env: Launch env captured for the note, or ``None``.

        Returns:
            ``(workspace, monitor, tile)``; invalid stored values are dropped
            after a warning so one bad field never blocks the reopen.
        """
        return parse_placement(env, note_id=note_id, on_invalid=self._log_invalid_placement)

    def _log_invalid_placement(self, field: str, raw: str, note_id: str) -> None:
        """Warn about a placement env value that could not be normalized.

        Args:
            field: ``workspace``, ``monitor``, or ``tile``.
            raw: The rejected raw env value.
            note_id: Note the value came from.
        """
        if self.logger is not None:
            self.logger.warn(
                f"notes_mode.py:agent_session_{field}_invalid",
                note_id=note_id,
                **{field: raw},
            )

    def _focus_or_launch_session(
        self,
        note_id: str,
        session_id: str,
        tmux_name: str | None,
        path: str,
        env: dict[str, str] | None,
    ) -> None:
        """Focus an already-open session window, else launch a fresh attach.

        Runs on the session-open worker thread. When the session already owns a
        Kitty window, reopening must not spawn a duplicate: it moves the window
        to the workspace designated by its project before activating it. When
        no window exists, reopening switches to that workspace before launching
        ``sessions attach`` so the new terminal is born in the correct place.
        Both individual and bulk reopen call this same placement path.

        Args:
            note_id: In-progress note id being opened.
            session_id: ACC registry id passed to ``sessions attach``.
            tmux_name: Live ``acc-*`` tmux name, or ``None`` when not running.
            path: Working directory for a fresh attach launch.
            env: Workspace placement env for a fresh attach launch.
        """
        workspace, monitor, tile = self._session_placement(note_id, env)
        self._launch_session_batches(
            [
                SessionOpenJob(
                    note_id=note_id,
                    session_id=session_id,
                    tmux_name=tmux_name,
                    path=path,
                    env=env,
                    workspace=workspace,
                    monitor=monitor,
                    tile=tile,
                )
            ]
        )


    def _wait_for_session_window(
        self,
        note_id: str,
        tmux_name: str | None,
        *,
        attempts: int = 100,
        delay: float = 0.1,
    ) -> int:
        """Wait for a launched attach's real Kitty platform window.

        This runs only on the session-open worker.  Resolving through the tmux
        client environment avoids Kitty's short-lived launcher PID, and makes
        bulk reopen genuinely serial: the next workspace is not selected until
        this attach has either been placed or timed out.
        """
        current_tmux = tmux_name
        for attempt in range(attempts):
            provider = self._live_tmux_provider
            if provider is not None:
                try:
                    current_tmux = provider(note_id) or current_tmux
                except Exception as error:  # pragma: no cover - defensive probe
                    if self.logger is not None:
                        self.logger.warn(
                            "notes_mode.py:session_tmux_refresh_failed",
                            note_id=note_id,
                            error=str(error),
                        )
            window_id = self._resolve_session_window(note_id, current_tmux)
            if window_id:
                self.log_entry(
                    "notes_mode.py:agent_session_attach_window_resolved",
                    note_id=note_id,
                    tmux=current_tmux or "",
                    window_id=window_id,
                    attempts=attempt + 1,
                )
                return window_id
            if attempt + 1 < attempts:
                time.sleep(delay)
        if self.logger is not None:
            self.logger.warn(
                "notes_mode.py:agent_session_attach_window_timeout",
                note_id=note_id,
                tmux=current_tmux or "",
                attempts=attempts,
            )
        return 0

    def _launch_session_batches(
        self,
        jobs: list[SessionOpenJob],
        *,
        background: bool = False,
    ) -> None:
        """Open sessions using their remembered display and project workspace/tile.

        This runs only on the session-open worker. Saved monitor lookup never
        blocks the input thread. Interactive opening groups workspaces; bulk
        opening waits for all windows before placing them without activation.

        Parameters: self - Notes controller; jobs - parsed reopen jobs;
            background - preserve the current workspace and focused window.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} jobs={object.__repr__(jobs)} background={background}")
        jobs = restore_session_monitor_choices(jobs)
        if background:
            self._launch_background_session_jobs(jobs)
            print(None)
            return

        pending: list[SessionOpenJob] = []
        for job in jobs:
            window_id = self._resolve_session_window(job.note_id, job.tmux_name)
            if not window_id:
                pending.append(job)
                continue
            activated = self._place_session_window(
                str(window_id),
                workspace=job.workspace,
                monitor=job.monitor,
                tile=job.tile,
                background=background,
            )
            print("notes_mode.py:agent_session_focus_existing", {'note_id': job.note_id, 'session_id': job.session_id, 'window_id': window_id, 'activated': activated, 'switched': not background, 'workspace': job.workspace})
        batches = plan_workspace_batches(pending)
        print("notes_mode.py:agent_session_batches_planned", {'batches': len(batches), 'launching': len(pending), 'focused': len(jobs) - len(pending)})
        for batch in batches:
            self._launch_interactive_workspace_batch(batch.workspace, list(batch.jobs))

        print(None)

    def _launch_background_session_jobs(self, jobs: list[SessionOpenJob]) -> None:
        """Open a bulk session set, then place it only after every window is ready.

        Ctrl+Shift+R intentionally keeps the user's active workspace untouched.
        All missing sessions are therefore spawned first, their real Kitty
        windows are resolved in one interleaved wait, and only then are the
        already-open and newly-opened windows placed together.  If any attach
        fails to produce a window, the set is left unchanged instead of
        applying a partial placement that can make a later retry inconsistent.

        Args:
            jobs: All attachable in-progress sessions captured by Ctrl+Shift+R.
        """
        existing: dict[str, int] = {}
        pending: list[SessionOpenJob] = []
        for job in jobs:
            window_id = self._resolve_session_window(job.note_id, job.tmux_name)
            if window_id:
                existing[job.note_id] = int(window_id)
            else:
                pending.append(job)

        launched = [job for job in pending if self._spawn_session_attach(job)]
        resolved = self._wait_for_session_windows(launched) if launched else {}
        windows = {**existing, **resolved}
        if len(windows) != len(jobs):
            self.log_entry(
                "notes_mode.py:agent_session_bulk_placement_deferred",
                expected=len(jobs),
                resolved=len(windows),
                launched=len(launched),
            )
            return

        self.log_entry(
            "notes_mode.py:agent_session_bulk_windows_ready",
            count=len(jobs),
        )
        for job in jobs:
            window_id = windows[job.note_id]
            monitor = (
                default_placement_monitor(job.monitor, logger=self.logger)
                if job.note_id in resolved
                else job.monitor
            )
            self._place_session_window(
                str(window_id),
                workspace=job.workspace,
                monitor=monitor,
                tile=job.tile,
                background=True,
            )
            self.log_entry(
                "notes_mode.py:agent_session_bulk_window_placed",
                note_id=job.note_id,
                window_id=window_id,
                workspace=job.workspace,
                monitor=monitor,
                tile=job.tile or "",
            )
        tiled = tile_window_groups(
            [str(windows[job.note_id]) for job in jobs], logger=self.logger
        )
        self.log_entry(
            "notes_mode.py:agent_session_bulk_workspaces_tiled",
            window_count=len(jobs),
            tiled=tiled,
        )

    def _launch_interactive_workspace_batch(
        self,
        workspace: int | None,
        jobs: list[SessionOpenJob],
    ) -> None:
        """Spawn and place an interactive group on its destination workspace.

        The bulk Ctrl+Shift+R path deliberately does not call this method:
        selecting a workspace here would change the operator's active desktop.

        Args:
            workspace: Shared destination workspace, or ``None`` to launch on
                whatever workspace is currently active.
            jobs: Jobs belonging to that workspace, in capture order.
        """
        if workspace is not None:
            switched = switch_to_workspace(workspace, logger=self.logger)
            self.log_entry(
                "notes_mode.py:agent_session_workspace_selected",
                workspace=workspace,
                switched=switched,
                count=len(jobs),
            )
        launched: list[SessionOpenJob] = []
        for job in jobs:
            if self._spawn_session_attach(job):
                launched.append(job)
        if not launched:
            return
        resolved = self._wait_for_session_windows(launched)
        tile_anchors: dict[int | None, str] = {}
        for job in launched:
            window_id = resolved.get(job.note_id, 0)
            if not window_id:
                continue
            # These windows were just opened, so they get the default: a
            # project without its own monitor lands on the desktop's main
            # monitor instead of on whichever monitor happened to hold the
            # focused window. The focus-existing branch in
            # ``_launch_session_batches`` deliberately keeps configured-only
            # placement so a window the user moved by hand is not dragged back.
            launch_monitor = default_placement_monitor(
                job.monitor, logger=self.logger
            )
            activated = self._place_session_window(
                str(window_id),
                workspace=job.workspace,
                monitor=launch_monitor,
                tile=job.tile,
                background=False,
            )
            self.log_entry(
                "notes_mode.py:agent_session_attach_window_placed",
                note_id=job.note_id,
                session_id=job.session_id,
                window_id=window_id,
                workspace=job.workspace,
                monitor=launch_monitor,
                configured_monitor=job.monitor,
                tile=job.tile or "",
                activated=activated,
            )
            tile_anchors[launch_monitor] = str(window_id)
        for monitor, window_id in tile_anchors.items():
            tiled = tile_window_group(window_id, logger=self.logger)
            self.log_entry(
                "notes_mode.py:agent_session_attach_window_tiled",
                workspace=workspace,
                monitor=monitor,
                window_id=window_id,
                tiled=tiled,
            )

    def _spawn_session_attach(self, job: SessionOpenJob) -> bool:
        """Spawn one ``sessions attach`` without waiting for its window.

        Terminal placement is deferred to this controller (the launcher would
        otherwise place each window itself), so the batch can position every
        window after they have all appeared.

        Args:
            job: The session to attach.

        Returns:
            ``True`` when the launcher accepted the spawn, ``False`` when it
            raised (already logged).
        """
        self.log_entry(
            "notes_mode.py:agent_session_attach",
            note_id=job.note_id,
            session_id=job.session_id,
            cwd=job.path,
            workspace=job.workspace,
        )
        try:
            launch_env = dict(job.env or {})
            launch_env[SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV] = "1"
            self.agent_launcher(
                ["agent-command-center", "sessions", "attach", job.session_id],
                job.path,
                launch_env,
            )
        except Exception as error:  # pragma: no cover - defensive launcher boundary
            if self.logger is not None:
                self.logger.error(
                    "notes_mode.py:agent_session_attach_failed",
                    note_id=job.note_id,
                    session_id=job.session_id,
                    error=str(error),
                )
            return False
        return True

    def _wait_for_session_windows(
        self,
        jobs: list[SessionOpenJob],
        *,
        attempts: int = 100,
        delay: float = 0.1,
    ) -> dict[str, int]:
        """Wait for a whole batch of attaches to own real Kitty windows.

        Polls every still-missing window once per round instead of draining the
        full timeout for one note before looking at the next, so N windows cost
        roughly the same wall time as one.

        Args:
            jobs: Jobs whose attach was spawned.
            attempts: Poll rounds before giving up on the stragglers.
            delay: Seconds slept between rounds.

        Returns:
            Mapping of note id to resolved platform window id; notes that timed
            out are absent.
        """
        resolved: dict[str, int] = {}
        if len(jobs) == 1:
            # A single window has nothing to interleave with, so keep using the
            # one-note waiter: it stays the seam that single-open callers (and
            # their tests) override.
            job = jobs[0]
            window_id = self._wait_for_session_window(
                job.note_id, job.tmux_name, attempts=attempts, delay=delay
            )
            if window_id:
                resolved[job.note_id] = window_id
            return resolved
        current_tmux = {job.note_id: job.tmux_name for job in jobs}
        for attempt in range(attempts):
            for job in jobs:
                if job.note_id in resolved:
                    continue
                provider = self._live_tmux_provider
                if provider is not None:
                    try:
                        current_tmux[job.note_id] = (
                            provider(job.note_id) or current_tmux[job.note_id]
                        )
                    except Exception as error:  # pragma: no cover - defensive probe
                        if self.logger is not None:
                            self.logger.warn(
                                "notes_mode.py:session_tmux_refresh_failed",
                                note_id=job.note_id,
                                error=str(error),
                            )
                window_id = self._resolve_session_window(
                    job.note_id, current_tmux[job.note_id]
                )
                if window_id:
                    resolved[job.note_id] = window_id
                    self.log_entry(
                        "notes_mode.py:agent_session_attach_window_resolved",
                        note_id=job.note_id,
                        tmux=current_tmux[job.note_id] or "",
                        window_id=window_id,
                        attempts=attempt + 1,
                    )
            if len(resolved) == len(jobs):
                return resolved
            if attempt + 1 < attempts:
                time.sleep(delay)
        for job in jobs:
            if job.note_id not in resolved and self.logger is not None:
                self.logger.warn(
                    "notes_mode.py:agent_session_attach_window_timeout",
                    note_id=job.note_id,
                    tmux=current_tmux[job.note_id] or "",
                    attempts=attempts,
                )
        return resolved

    def _place_session_window(
        self,
        window_id: str,
        *,
        workspace: int | None,
        monitor: int | None,
        tile: str | None,
        background: bool = False,
    ) -> bool:
        """Place a Kitty XID; return whether it was interactively activated.

        ``background`` preserves focus, including workspace-only placements.
        """
        if workspace is not None:
            move_window_to_workspace(window_id, workspace, logger=self.logger)
        if monitor is not None or tile is not None:
            apply_workspace_monitor_placement(
                [window_id],
                monitor=monitor,
                tile=tile,
                activate=activate_window,
                logger=self.logger,
            )
        if background:
            return False
        return activate_window(window_id, logger=self.logger)

    def _handoff_chat_to_agent(self, index: int) -> RouteDecision:
        """Open the receiving-model picker for an in-progress task's live chat.

        Ctrl+Alt+Enter enters the existing CLI/model/effort selector so the
        receiving model can differ from the live source agent. Confirming the
        picker captures the linked ACC session's full tmux transcript, creates
        a fresh git worktree, and launches the chosen agent with the transcript
        as its prompt. The eventual subprocess work remains off the grabbed
        evdev loop (see AGENTS.md "Input / evdev safety").

        Args:
            index: Unified browse-list index of the selected in-progress task.

        Returns:
            A swallow decision. Without a monitor-confirmed live session this
            is deliberately a no-op.
        """
        entry = self._entry_at_unified_index(index)
        provider = self._agent_session_provider
        session_id = (
            provider(entry.id) if entry is not None and provider is not None else None
        )
        if entry is None or not session_id:
            self.log_entry(
                "notes_mode.py:chat_handoff_skipped",
                note_id=entry.id if entry is not None else None,
                reason="no_live_session",
            )
            return False, None, None
        repo_path = self._resolve_agent_path_for_note(entry) or self.projects_root
        self._handoff_session_id = session_id
        self._handoff_note_id = entry.id
        self._handoff_repo_path = repo_path
        self._handoff_editor.reset()
        self._agent_note = entry.text
        self._agent_note_id = entry.id
        self._agent_multi_ids = []
        self._clear_agent_config_state()
        self._agent_cli = None
        self._agent_model_flag = None
        self._agent_effort_flag = None
        self._agent_cursor = 0
        self._agent_preset_mode = False
        self._agent_preset_edit_id = None
        self._agent_projects = []
        self._agent_path = repo_path
        self._agent_stage = "cli"
        self.mode = "agent"
        self.log_entry(
            "notes_mode.py:chat_handoff_picker_opened",
            note_id=entry.id,
            session_id=session_id,
            repo_path=repo_path,
        )
        self.overlay.update(self._render_agent_menu())
        return False, None, None

    def _launch_retry(self) -> RouteDecision:
        """Relaunch the retried note's agent with the typed extra context.

        The prompt is the original note text plus the popup's context block
        (see :func:`build_retry_prompt`); the launch reuses the insta-send
        path, so the note's current stored harness/model/effort, project repo,
        worktree, night mode, and in-progress linkage env vars all apply
        exactly as on a first launch.

        Returns:
            A swallow decision, back in the browse list.
        """
        entry = self._entry_by_id(self._retry_note_id)
        self._retry_note_id = None
        self.mode = "view"
        if entry is None or not entry.agent_harness:
            # The note vanished (or lost its config) while the popup was open.
            self.log_entry(
                "notes_mode.py__retry_launch_skipped",
                reason="note_missing_or_unconfigured",
            )
            self.overlay.update(self._render_view())
            return False, None, None
        extra_context = self._retry_editor.buffer
        self._instasend_entry(
            entry, prompt_text=build_retry_prompt(entry.text, extra_context)
        )
        self.log_entry(
            "notes_mode.py__retry_launched",
            note_id=entry.id,
            harness=entry.agent_harness,
            model=entry.agent_model,
            effort=entry.agent_effort,
            extra_context_chars=len(extra_context.strip()),
        )
        self.overlay.update(self._render_view())
        return False, None, None


    def _cannot_one_agent_confirmation_line(self) -> str:
        """Return the in-overlay prompt for a pending cannot-one-agent send.

        Names the marked note and states that it was flagged as not doable
        with one agent, so Enter is an explicit override.
        """
        pending = self._pending_cannot_one_agent or {}
        preview = pending.get("preview") or "this note"
        return _join_hint_segments(
            f"⚠ «{preview}» was marked as not doable with one agent — "
            "really send to an agent?",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_cannot_one_agent_confirm_popup(self) -> None:
        """Render the cannot-one-agent confirmation in the danger-red popup.

        No-op when no popup overlay is wired (the inline footer prompt is the
        fallback, same family as Shift+Del).
        """
        if self.confirm_overlay is None or self._pending_cannot_one_agent is None:
            return
        self._show_confirmation_popup(self._cannot_one_agent_confirmation_line())

    def _maybe_confirm_cannot_one_agent(
        self,
        entries: list,
        *,
        resume: str,
        note_id: str | None = None,
    ) -> RouteDecision | None:
        """Arm the red confirm when any entry is marked cannot-one-agent.

        Returns a swallow decision when the confirmation was armed so the
        caller stops before launching. Returns ``None`` when the send may
        proceed (no mark, or the one-shot bypass after Enter on the popup).

        Args:
            entries: Notes about to be sent; any with ``cannot_one_agent``
                triggers the gate.
            resume: Which send path to re-enter after Enter confirms —
                ``"promote_and_agent"``, ``"send_marked"``, or ``"send_saved"``.
            note_id: Stable id needed when ``resume`` is ``"send_saved"``.
        """
        if self._cannot_one_agent_bypass:
            self._cannot_one_agent_bypass = False
            return None
        marked = [
            entry
            for entry in entries
            if self._effective_cannot_one_agent(entry)
        ]
        if not marked:
            return None
        first = marked[0]
        text = first.text if first is not None else ""
        preview = text if len(text) <= 40 else text[:37] + "…"
        self._pending_cannot_one_agent = {
            "preview": preview,
            "resume": resume,
            "note_id": note_id,
        }
        self.log_entry(
            "notes_mode.py__arm_cannot_one_agent_confirm",
            resume=resume,
            note_id=note_id or (first.id if first is not None else ""),
            marked_count=len(marked),
        )
        self._show_cannot_one_agent_confirm_popup()
        if self.active:
            self.overlay.update(self._render_view())
        return False, None, None

    def _send_marked_to_agent(self) -> RouteDecision:
        """Send every multi-selected note to a coding agent at once.

        Only notes with a resolvable project repository are promoted into
        in progress and launched. Untagged / pathless selections stay in
        their source collection; when none of the marks are repo-ready the
        first such note opens the single-note repo/project UI so the user
        still sees the “add a repo” path. When every ready note carries a
        complete stored agent config they all insta-send immediately;
        otherwise the CLI/model/effort selector opens once and the confirmed
        picks fan out to every ready note. The project stage is skipped for
        multi-send — each launch resolves its repo per note.

        Returns:
            A route decision swallowing the key.
        """
        marked_entries = [
            entry
            for index in self._marked_display_indices()
            if (entry := self._entry_at_unified_index(index)) is not None
        ]
        if not marked_entries or self.in_progress_store is None:
            return False, None, None
        gated = self._maybe_confirm_cannot_one_agent(
            marked_entries, resume="send_marked"
        )
        if gated is not None:
            return gated
        ready_entries = [
            entry
            for entry in marked_entries
            if self._entry_has_resolvable_repo(entry)
        ]
        skipped = len(marked_entries) - len(ready_entries)
        if skipped:
            self.log_entry(
                "notes_mode.py__multi_send_skip_no_repo",
                skipped=skipped,
                ready=len(ready_entries),
            )
        if not ready_entries:
            # Nothing eligible: clear marks and open the single-note send flow
            # for the first marked row so the repo/project UI still appears.
            first = marked_entries[0]
            self._clear_multi_select()
            self._focus_note_id(first.id)
            return self._enter_agent_menu()
        ready_ids = [entry.id for entry in ready_entries]
        self._promote_marked_to_in_progress(ready_ids)
        entries = [
            entry
            for note_id in ready_ids
            if (entry := self._entry_by_id(note_id)) is not None
        ]
        self._clear_multi_select()
        if not entries:
            self.overlay.update(self._render_view())
            return False, None, None
        if all(self._entry_has_full_agent_config(entry) for entry in entries):
            for entry in entries:
                self._instasend_entry(entry)
            self.log_entry(
                "notes_mode.py__multi_send_instasend", count=len(entries)
            )
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        return self._enter_agent_menu_multi([entry.id for entry in entries])

    def _save_dispatch_skills(self) -> RouteDecision:
        """Persist the picked skills onto the note and return to the browse view.

        The note is located by its stable id so a list that re-sorted while the
        picker was open still writes to the right row.

        Returns:
            A no-consume route decision; the overlay shows the browse view.
        """
        note_id = self._dispatch_skill_note_id
        index = next(
            (
                slot
                for slot, entry in enumerate(self.store.read_entries_sorted())
                if entry.id == note_id
            ),
            None,
        )
        if index is not None:
            self.store.set_dispatch_skills_at(index, self._dispatch_skill_picked)
            self.log_entry(
                "notes_mode.py__save_dispatch_skills",
                note_id=note_id or "",
                picked=list(self._dispatch_skill_picked),
            )
        self._dispatch_skill_note_id = None
        self.mode = "view"
        self._reload_active_lists()
        self.overlay.update(self._render_view())
        return False, None, None

    def _cancel_dispatch_skills(self) -> RouteDecision:
        """Leave the picker without writing the toggled skills to the note.

        Returns:
            A no-consume route decision; the overlay shows the browse view.
        """
        self.log_entry(
            "notes_mode.py__cancel_dispatch_skills",
            note_id=self._dispatch_skill_note_id or "",
            discarded=list(self._dispatch_skill_picked),
        )
        self._dispatch_skill_note_id = None
        self._dispatch_skill_picked = []
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None


    def _clear_dispatch_prompt(self) -> None:
        """Drop all in-flight dispatch-run state (also clears the flow flag)."""
        self._dispatch_prompt_stage = None
        self._dispatch_prompt_catalog = []
        self._dispatch_prompt_skills = []
        self._dispatch_prompt_rows = []
        self._dispatch_prompt_projects = []
        self._dispatch_prompt_scoped = False
        self._dispatch_prompt_cursor = 0
        self._dispatch_prompt_editor.reset("")

    def _dispatch_prompt_row_count(self) -> int:
        """Return how many selectable rows the current stage shows."""
        if self._dispatch_prompt_stage == "projects":
            return len(self._dispatch_prompt_rows)
        return len(self._dispatch_prompt_catalog)

    def _toggle_dispatch_prompt_row(self) -> None:
        """Check/uncheck the highlighted row, preserving pick order."""
        if self._dispatch_prompt_stage == "projects":
            rows = self._dispatch_prompt_rows
            picked = self._dispatch_prompt_projects
            key = rows[self._dispatch_prompt_cursor].id if rows else ""
        else:
            catalog = self._dispatch_prompt_catalog
            picked = self._dispatch_prompt_skills
            key = catalog[self._dispatch_prompt_cursor].name if catalog else ""
        if not key:
            return
        if key in picked:
            picked.remove(key)
        else:
            picked.append(key)
        self.log_entry(
            "notes_mode.py__toggle_dispatch_prompt_row",
            stage=self._dispatch_prompt_stage or "",
            row=key,
            picked=len(picked),
        )


    def _advance_dispatch_prompt(self) -> RouteDecision:
        """Move the dispatch run one stage forward on Enter.

        Skills → projects requires at least one skill; projects → launch
        requires at least one project and then hands the run to the shared
        agent CLI/model/effort menu (the same selector note sends use), so the
        harness choice and its per-CLI skill rendering stay in one place.

        Returns:
            A no-consume route decision.
        """
        if self._dispatch_prompt_stage == "skills":
            if not self._dispatch_prompt_skills:
                # Enter on an empty selection picks the highlighted skill
                # rather than dead-ending the flow.
                self._toggle_dispatch_prompt_row()
            if not self._dispatch_prompt_skills:
                return False, None, None
            if not self._dispatch_prompt_scoped:
                self._dispatch_prompt_stage = "projects"
                self._dispatch_prompt_cursor = 0
                self.overlay.update(self._render_dispatch_prompt())
                return False, None, None
            # Scoped runs already know their repo, so Enter on the skill stage
            # confirms the run instead of opening the project picker.
        if not self._dispatch_prompt_projects:
            self._toggle_dispatch_prompt_row()
        if not self._dispatch_prompt_projects:
            return False, None, None
        self.log_entry(
            "notes_mode.py__dispatch_prompt_confirmed",
            skills=list(self._dispatch_prompt_skills),
            projects=len(self._dispatch_prompt_projects),
            context=len(self._dispatch_prompt_editor.buffer.strip()),
        )
        # The repos are already chosen, so the shared agent menu opens straight
        # at the CLI stage; the "launch" marker makes _launch_agent hand the
        # settled harness back to _launch_dispatch_prompt instead of a note.
        self._dispatch_prompt_stage = "launch"
        self._agent_multi_ids = []
        self._agent_note = (
            f"dispatch run · {len(self._dispatch_prompt_projects)} projects"
        )
        self._agent_note_id = None
        # A dispatch run must never inherit a leftover config-edit context; if
        # it did, the final stage would save a project config instead of launch.
        self._clear_agent_config_state()
        self._agent_cli = None
        self._agent_model_flag = None
        self._agent_effort_flag = None
        self._agent_cursor = 0
        self._agent_path = None
        self._agent_untagged_folder = None
        # The repos are already picked here, so Esc from the CLI stage must
        # leave the flow instead of falling back into a stale project picker.
        self._agent_projects = []
        self._agent_stage = "cli"
        self.mode = "agent"
        self.overlay.update(self._render_agent_menu())
        return False, None, None

    def _launch_dispatch_prompt(self) -> RouteDecision:
        """Launch one agent per picked project for the confirmed dispatch run.

        Called from :meth:`_launch_agent` once the shared menu has settled the
        CLI/model/effort. Each project gets its own terminal in its own repo
        with the per-harness skill invocations leading the prompt.

        Returns:
            A no-consume route decision back in the browse view.
        """
        cli = self._agent_cli or ""
        model_flag = self._agent_model_flag
        effort = getattr(self, "_agent_effort_flag", None)
        skills = list(self._dispatch_prompt_skills)
        context = self._dispatch_prompt_editor.buffer
        launched = 0
        for project_id in list(self._dispatch_prompt_projects):
            project = next(
                (row for row in self._dispatch_prompt_rows if row.id == project_id),
                None,
            )
            path = (project.path or "").strip() if project is not None else ""
            if project is None or not path:
                self.log_entry(
                    "notes_mode.py__launch_dispatch_prompt_skipped",
                    project_id=project_id,
                )
                continue
            prompt = _prepend_dispatch_skills(
                _dispatch_prompt_body(project.name, path, context), skills, cli
            )
            self._launch_agent_now(cli, model_flag, effort, prompt, path)
            launched += 1
        self.log_entry(
            "notes_mode.py__launch_dispatch_prompt",
            skills=skills,
            launched=launched,
            harness=cli,
        )
        self._clear_dispatch_prompt()
        self._agent_effort_flag = None
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None





    def _refresh_transfer_token_estimate_from_prompt(self) -> None:
        """Update context-fill estimate from free-text only (hotkey-safe).

        Never calls tmux; scrollback capture belongs on the background launch
        path. When a prior async capture filled ``_transfer_transcript_preview``
        that size is included, but nothing captures here.
        """
        parts = [self._transfer_editor.buffer]
        if self._transfer_transcript_preview:
            parts.append(self._transfer_transcript_preview)
        self._transfer_token_estimate = estimate_transfer_tokens(
            "\n".join(part for part in parts if part)
        )


    def _stay_in_transfer_after_model_edit(self) -> RouteDecision:
        """Keep transfer mode after Alt model chords re-render the browse list.

        The shared model-cycle helpers switch ``mode`` back to ``view`` and
        redraw the list; restore transfer mode and refresh the transfer
        overlay so the user keeps the continue prompt with updated
        harness/model/effort visible.
        """
        self.mode = "transfer"
        self.overlay.update(self._render_transfer())
        return False, None, None

    def _run_transfer_launch(
        self,
        *,
        note_id: str,
        note_text: str,
        worktree: str,
        user_prompt: str,
        session_id: str | None,
        compact: bool,
        harness: str | None,
        model: str | None,
        effort: str | None,
        notes_file: str | None,
    ) -> None:
        """Background: invoke ACC transfer (capture+compact owned by ACC).

        Must never run on the grabbed evdev hotkey thread. Production path
        hands ``--session-id`` / ``--compact`` to ACC and does **not**
        pre-compact locally (avoids double-compact and fail-closed before
        ACC's OpenRouter path runs). Local capture/compact only when the
        ACC binary is missing (fallback launcher).
        """
        binary = resolve_acc_binary() or "agent-command-center"
        argv = build_acc_transfer_argv(
            worktree=worktree,
            prompt=user_prompt,
            session_id=session_id,
            compact=bool(compact),
            harness=harness,
            model=model,
            effort=effort,
            note_id=note_id,
            notes_file=notes_file,
            note_text=note_text,
            binary=binary,
        )
        result = invoke_acc_transfer(argv)
        if result.ok:
            self._mark_note_transferred(note_id)
            self.log_entry(
                "notes_mode.py__transfer_launched",
                note_id=note_id,
                worktree=worktree,
                via="acc",
            )
            return
        if result.detail != "acc_binary_missing":
            self.log_entry(
                "notes_mode.py__transfer_acc_failed",
                note_id=note_id,
                returncode=result.returncode,
                detail=result.detail,
                stderr=(result.stderr or "")[:300],
            )
            return
        # Fallback when ACC is not installed: capture + optional compact here.
        compact_body: str | None = None
        transcript: str | None = None
        if session_id:
            try:
                transcript = self._chat_capturer(session_id)
            except Exception as exc:  # pragma: no cover
                self.log_entry(
                    "notes_mode.py__transfer_capture_failed",
                    note_id=note_id,
                    error=str(exc),
                )
                transcript = None
        if compact and transcript:
            compact_body = compact_transcript_text(transcript)
        allowed, reason = transfer_launch_allowed(
            user_prompt=user_prompt,
            compact=compact,
            transcript_available=bool(transcript),
            compact_text=compact_body,
        )
        if not allowed:
            self.log_entry(
                "notes_mode.py__transfer_launch_refused",
                note_id=note_id,
                reason=reason,
            )
            return
        self._run_transfer_launch_fallback(
            note_id=note_id,
            note_text=note_text,
            worktree=worktree,
            user_prompt=user_prompt,
            transcript=transcript,
            compact_body=compact_body,
            compact=compact,
            harness=harness,
            model=model,
            effort=effort,
            notes_file=notes_file,
        )

    def _run_transfer_launch_fallback(
        self,
        *,
        note_id: str,
        note_text: str,
        worktree: str,
        user_prompt: str,
        transcript: str | None,
        compact_body: str | None,
        compact: bool,
        harness: str | None,
        model: str | None,
        effort: str | None,
        notes_file: str | None,
    ) -> None:
        """Launch a transfer locally when ACC is unavailable.

        Parameters: self - controller; note_id - note identifier; note_text - source note;
            worktree - target path; user_prompt - guidance; transcript - captured transcript;
            compact_body - compacted transcript; compact - compaction flag; harness - launcher;
            model - selected model; effort - requested reasoning; notes_file - notes path.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_id={note_id} note_text={note_text} worktree={worktree} user_prompt={user_prompt} transcript={transcript} compact_body={compact_body} compact={compact} harness={harness} model={model} effort={effort} notes_file={notes_file}")
        transcript_path = None
        if transcript:
            transcript_path = package_transcript_markdown(
                worktree,
                transcript,
                compact_body=compact_body if compact else None,
            )
        prompt = build_transfer_prompt(
            worktree_path=worktree,
            user_prompt=user_prompt,
            transcript_path=transcript_path,
            compact=bool(compact and compact_body),
            note_text=note_text,
        )
        cli = harness or "ca"
        model_flag = self._agent_model_flag_for(cli, model)
        effort_flag = self._agent_effort_flag_for(cli, effort, model)
        extra_env = {
            PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: note_id,
        }
        if notes_file:
            extra_env[PHRASE_AUTOMATION_NOTES_FILE_ENV] = notes_file
        try:
            self.agent_launcher(
                self._build_agent_argv(cli, model_flag, effort_flag, prompt),
                worktree,
                extra_env,
            )
        except Exception as error:  # pragma: no cover
            self.log_entry(
                "notes_mode.py__transfer_fallback_failed",
                note_id=note_id,
                error=str(error),
            )
            print(None)
            return
        self._mark_note_transferred(note_id)
        self.log_entry(
            "notes_mode.py__transfer_launched",
            note_id=note_id,
            worktree=worktree,
            via="fallback",
        )
        print(None)

    def _change_agent_untagged_folder(self) -> RouteDecision:
        """Re-pick (Alt+R) the folder a pending uncategorized send launches in.

        Opens the desktop folder chooser, remembers the choice for the next
        session, and leaves the confirmation prompt standing with the new
        target shown. Cancelling the chooser keeps the previous folder.

        Returns:
            A route decision swallowing the key; the prompt stays up.
        """
        pending = self._pending_agent_untagged
        if pending is None:
            return False, None, None
        chosen = uncategorized_send.pick_and_remember_folder(
            start=pending.get("folder") or None, logger=self.logger
        )
        if chosen is not None:
            pending["folder"] = chosen
        self.log_entry(
            "notes_mode.py__change_agent_untagged_folder",
            folder=chosen,
            cancelled=chosen is None,
        )
        self._show_agent_untagged_confirm_popup()
        self.overlay.update(self._render_view())
        return False, None, None

    def _send_agent_untagged_to_folder(self) -> RouteDecision:
        """Send (Alt+Enter) the pending untagged note without picking a project.

        Uses the folder shown in the prompt — the remembered one, or
        ``~/projects`` when it holds repositories. When neither is known the
        folder chooser opens first and the choice is remembered; cancelling it
        leaves the confirmation prompt standing so nothing is sent by accident.

        A note that already carries an agent configuration (harness/model/
        effort from a preset or the per-note editor) launches immediately in
        that folder — Alt+Enter is the "send anyway" key, so re-picking the
        model it already has would defeat it. Only a note without a stored
        harness falls back to the CLI stage of the send menu.

        Returns:
            A route decision swallowing the key; on success the agent launches
            in that folder, or the flow jumps to the CLI stage when the note
            has no stored harness.
        """
        pending = self._pending_agent_untagged
        if pending is None:
            return False, None, None
        folder = pending.get("folder") or ""
        if not folder:
            folder = uncategorized_send.pick_and_remember_folder(
                logger=self.logger
            ) or ""
            pending["folder"] = folder
        if not folder:
            # No folder chosen: keep the confirmation up instead of launching
            # an agent in an arbitrary working directory.
            self.log_entry("notes_mode.py__agent_untagged_send_no_folder")
            self._show_agent_untagged_confirm_popup()
            self.overlay.update(self._render_view())
            return False, None, None
        note_id = pending["id"]
        self._pending_agent_untagged = None
        self._hide_confirm_popup()
        entry = self._entry_by_id(note_id)
        if entry is None:
            self.overlay.update(self._render_view())
            return False, None, None
        self._agent_note = entry.text
        self._agent_note_id = entry.id
        self._agent_projects = []
        self._agent_path = folder
        self._agent_untagged_folder = folder
        self._agent_stage = "cli"
        self._agent_cursor = 0
        if entry.agent_harness:
            # The note already knows its harness/model/effort: resolve them to
            # launcher flags and go through the shared launch path (promotion
            # to in-progress, linkage env, return to the browse list) instead
            # of asking again in the menu.
            self._agent_cli = entry.agent_harness
            self._agent_model_flag = self._agent_model_flag_for(
                entry.agent_harness, entry.agent_model
            )
            self._agent_effort_flag = self._agent_effort_flag_for(
                entry.agent_harness, entry.agent_effort
            )
            self.log_entry(
                "notes_mode.py__send_agent_untagged_instasend",
                note_id=note_id,
                folder=folder,
                harness=entry.agent_harness,
                model=entry.agent_model,
            )
            return self._launch_agent()
        self.mode = "agent"
        self.log_entry(
            "notes_mode.py__send_agent_untagged_to_folder",
            note_id=note_id,
            folder=folder,
        )
        self.overlay.update(self._render_agent_menu())
        return False, None, None


    def _resolve_agent_path_for_note(self, entry: NoteEntry | None) -> str:
        """Return the launch directory for a note's stored/linked config.

        A note with an assigned work-in-progress worktree (Shift+W picker)
        launches inside that worktree so a fresh context window / newer model
        continues the earlier attempt. Otherwise a note tagged with a project
        whose repo path exists is launched at that project's **default/main
        checkout** — never under the shared ``.worktrees`` store unless the
        note explicitly carries ``agent_worktree``. Failing a project tag the
        configured projects root is used so the agent still opens in a
        sensible directory. The path is resolved fresh each launch because a
        project's tagged repo (or the worktree on disk) can change between
        sessions.

        Args:
            entry: The note whose worktree/project selects the launch directory.

        Returns:
            An absolute directory path for the terminal the agent opens in.
        """
        note_id = entry.id if entry is not None else None
        if (
            entry is not None
            and entry.agent_worktree
            and os.path.isdir(entry.agent_worktree)
        ):
            self.log_entry(
                "notes_mode.py:_resolve_agent_path_for_note",
                note_id=note_id,
                path=entry.agent_worktree,
                path_source="agent_worktree",
            )
            return entry.agent_worktree
        if entry is not None and entry.project:
            projects = self.store.read_projects()
            project = next((pr for pr in projects if pr.id == entry.project), None)
            if project is not None and project.path and os.path.isdir(project.path):
                resolved = resolve_default_project_checkout(project.path)
                path_source = (
                    "project_normalized_from_worktree"
                    if is_under_shared_worktrees_store(project.path)
                    and resolved != os.path.abspath(os.path.expanduser(project.path))
                    else "project"
                )
                self.log_entry(
                    "notes_mode.py:_resolve_agent_path_for_note",
                    note_id=note_id,
                    path=resolved,
                    path_source=path_source,
                    project_path=project.path,
                )
                return resolved
        folder = self._agent_untagged_folder
        if folder and os.path.isdir(folder):
            # Alt+Enter "send here": the untagged note has no project tag, so
            # without this the launch would fall back to the projects root and
            # silently ignore the folder the user just confirmed.
            self.log_entry(
                "notes_mode.py:_resolve_agent_path_for_note",
                note_id=note_id,
                path=folder,
                path_source="uncategorized_send_folder",
            )
            return folder
        self.log_entry(
            "notes_mode.py:_resolve_agent_path_for_note",
            note_id=note_id,
            path=self.projects_root,
            path_source="projects_root",
        )
        return self.projects_root

    def _agent_launch_extra_env(self) -> dict[str, str]:
        """Return linkage env vars when launching from an in-progress note."""
        note_id = (self._agent_note_id or "").strip()
        if not note_id or self.in_progress_store is None:
            return {}
        if not any(entry.id == note_id for entry in self.in_progress_entries):
            return {}
        return {
            PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: note_id,
            PHRASE_AUTOMATION_NOTES_FILE_ENV: str(self.in_progress_store.path),
        }

    def _build_agent_argv(
        self, cli: str, model_flag: str | None, effort_flag: str | None,
        note: str, image_paths: Iterable[str] = (), *, night_mode: bool = False,
    ) -> list[str]:
        """Build launcher flags and a single task prompt with startup steps and optional night-mode tail.

        Parameters: self - Notes controller; cli - harness launcher;
            model_flag - optional model selector; effort_flag - optional reasoning;
            note - user task and dispatch skills; image_paths - cached attachments;
            night_mode - append the overnight no-questions instruction at the very end.
        Returns: launcher argv preserving flags and appending night mode at the end when enabled.
        """
        print(
            f"self={object.__repr__(self)} cli={cli} model_flag={model_flag} "
            f"effort_flag={effort_flag} note_len={len(note)} "
            f"image_count={len(image_paths) if hasattr(image_paths, '__len__') else 'iterable'} "
            f"night_mode={night_mode}"
        )
        cli = self._launch_harness_for_model(cli, model_flag)
        argv: list[str] = [cli]
        option = self._model_option_for_selection(cli, model_flag)
        # The legacy oa send path uses its configured server-side Ox Alpha default; legacy flag "-hy3" retained for backwards compatibility;
        # explicit model selections from Ctrl+M/configuration use --model.
        if model_flag and cli == "oa" and model_flag not in ("stealth/ox-alpha", "-hy3"):
            argv.extend(model_launch_args(option) if option is not None else ["--model", model_flag])
        elif model_flag and cli != "oa" and cli != "qa":
            argv.extend(model_launch_args(option) if option is not None else [model_flag])
        if effort_flag:
            argv.append(effort_flag)
        for image_path in image_paths:
            argv.extend(["--image", image_path])
        effective_night_mode = night_mode or note.endswith(NIGHT_MODE_PROMPT_SUFFIX)
        body = strip_night_mode_suffix(note) if effective_night_mode else note
        final_prompt = _agent_startup_prompt(body)
        if effective_night_mode:
            final_prompt = append_night_mode_suffix(final_prompt)
        argv.append(final_prompt)
        print(f"argv_len={len(argv)}")
        return argv

    def _launch_agent_now(
        self,
        cli: str,
        model_flag: str | None,
        effort_flag: str | None,
        note: str,
        path: str | None,
        extra_env: dict[str, str] | None = None,
        entry: NoteEntry | None = None,
        allow_worktree_path: bool = False,
    ) -> None:
        """Open the shared Notes terminal with prompt, account and task linkage.

        Parameters: self - controller; cli - harness; model_flag - model selector;
            effort_flag - reasoning selector; note - original task text; path - launch checkout;
            extra_env - explicit note linkage and placement; entry - selected note or None;
            allow_worktree_path - accept an explicitly assigned worktree.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}, cli={cli}, model_flag={model_flag}, effort_flag={effort_flag}, note={note}, path={path}, extra_env={extra_env}, entry={entry}, allow_worktree_path={allow_worktree_path}")
        resolved_cli = self._launch_harness_for_model(cli, model_flag)
        if resolved_cli != cli:
            self.log_entry(
                "notes_mode.py:legacy_model_harness_resolved",
                previous_harness=cli, harness=resolved_cli, model=model_flag,
            )
            cli = resolved_cli
        launch_entry = entry or self._entry_by_id(
            (extra_env or {}).get(PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV)
            or getattr(self, "_agent_note_id", None)
        )
        launch_note = note
        # Single path policy: explicit Shift+W worktree, else project main
        # checkout (never a bare shared-.worktrees path). Re-resolve through
        # ``launch_entry`` so interactive send (which may pass a stale
        # ``path``) matches insta-send/scheduled launches.
        if launch_entry is not None:
            path = self._resolve_agent_path_for_note(launch_entry)
            if (
                launch_entry.agent_worktree
                and os.path.isdir(launch_entry.agent_worktree)
            ):
                # Assigned WIP worktree: append the continue-from-WIP prompt.
                launch_note = launch_note + _wip_worktree_prompt(
                    launch_entry.agent_worktree
                )
        elif path and not allow_worktree_path:
            # No note entry: still refuse to start under the shared store when
            # the caller handed us a .worktrees path without an assignment.
            path = resolve_default_project_checkout(path)
        # Dispatch skills: the note's picked skills lead the prompt so the
        # agent loads them before reading the task. Rendered per harness by
        # ``skill_invocation`` (slash command for Claude-family CLIs, plain
        # instruction for the codex family) and prepended here so every launch
        # path that routes through this method inherits the behaviour.
        if launch_entry is not None and launch_entry.dispatch_skills:
            launch_note = _prepend_dispatch_skills(
                launch_note, launch_entry.dispatch_skills, cli
            )
            self.log_entry(
                "notes_mode.py:dispatch_skills_prepended",
                skills=list(launch_entry.dispatch_skills),
                harness=cli,
            )
        night_mode_enabled = bool(launch_entry is not None and launch_entry.night_mode)
        image_paths: list[str] = []
        if launch_entry is not None:
            for image_name in launch_entry.images:
                try:
                    image_paths.append(str(self.image_manager.path_for(image_name)))
                except ValueError:
                    if self.logger is not None:
                        self.logger.warn(
                            "notes_mode.py:agent_image_skipped_invalid_name",
                            note_id=launch_entry.id,
                        )
        argv = self._build_agent_argv(
            cli,
            model_flag,
            effort_flag,
            launch_note,
            image_paths,
            night_mode=night_mode_enabled,
        )
        # Keep user prompt and private cache paths out of diagnostic logs; the
        # image count below is sufficient to verify attachment forwarding.
        log_argv = argv[: -(len(image_paths) * 2 + 1)]
        codex_instance = (
            available_codex_instance(self._effective_codex_instance(launch_entry))
            if cli == "ca" and launch_entry is not None
            else None
        )
        self.log_entry(
            "notes_mode.py__launch_agent",
            argv=log_argv,
            cwd=path,
            image_count=len(image_paths),
            codex_instance=codex_instance,
            in_progress_note_id=(extra_env or {}).get(
                PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV, ""
            ),
        )
        launch_env = self._workspace_env_for_entry(launch_entry, extra_env)
        if cli == "ca":
            # A note override is launch-local. Absence deliberately removes a
            # process-level value so plain notes follow ACC's persisted caN
            # selection instead of inheriting a stale app environment.
            if codex_instance is None:
                if launch_env is not None:
                    launch_env = dict(launch_env)
                    launch_env.pop(ACC_CODEX_INSTANCE_ENV, None)
            else:
                launch_env = dict(launch_env or {})
                launch_env[ACC_CODEX_INSTANCE_ENV] = str(codex_instance)
        try:
            self.agent_launcher(argv, path or self.projects_root, launch_env)
        except Exception as error:  # pragma: no cover - defensive
            if self.logger is not None:
                self.logger.error(
                    "notes_mode.py:_launch_agent_failed", error=str(error)
                )
        print(None)

    def _launch_agent(self) -> RouteDecision:
        """Open a terminal running the picked agent command in the repo.

        Delegates to :meth:`_launch_agent_now` with the interactive flow's
        selected CLI/model/effort, then returns to the browse list.

        Returns:
            A route decision swallowing the key, back in the browse list.
        """
        effort = getattr(self, "_agent_effort_flag", None)
        if self._dispatch_prompt_stage == "launch":
            # Shift+Z dispatch run: no note behind it, and one terminal per
            # picked project rather than a single launch.
            return self._launch_dispatch_prompt()
        worktree_path = self._agent_worktree_launch
        if worktree_path:
            # Alt+W "a": a brand new instance in the picked worktree. There is
            # no note behind it, so the prompt carries the skill + worktree
            # context and the path is used verbatim (no main-checkout detour).
            self._agent_worktree_launch = None
            self._agent_effort_flag = None
            self._launch_agent_now(
                self._agent_cli or "",
                self._agent_model_flag,
                effort,
                _worktree_agent_prompt(worktree_path),
                worktree_path,
                allow_worktree_path=True,
            )
            self.log_entry(
                "notes_mode.py:worktree_agent_launched",
                path=worktree_path,
                harness=self._agent_cli,
            )
            self.mode = "worktree_diff"
            self.overlay.update(self._render_worktree_diff())
            return False, None, None
        if self._handoff_session_id and self._handoff_note_id:
            note_id = self._handoff_note_id
            entry = self._entry_by_id(note_id)
            note_text = entry.text if entry is not None else (self._agent_note or "")
            session_id = self._handoff_session_id
            repo_path = (
                self._handoff_repo_path or self._agent_path or self.projects_root
            )
            cli = self._agent_cli or ""
            model_flag = self._agent_model_flag
            extra_context = self._handoff_editor.buffer
            self._clear_handoff_state()
            self._agent_effort_flag = None
            self.mode = "view"
            self.overlay.update(self._render_view())
            self.log_entry(
                "notes_mode.py:chat_handoff_started",
                note_id=note_id,
                session_id=session_id,
                harness=cli,
            )

            def _handoff() -> None:
                self._run_chat_handoff(
                    note_id,
                    note_text,
                    session_id,
                    repo_path,
                    cli,
                    model_flag,
                    effort,
                    extra_context,
                )

            self._handoff_thread_runner(_handoff)
            return False, None, None
        multi_ids = list(self._agent_multi_ids)
        self._agent_multi_ids = []
        if multi_ids:
            # A multi-select send fans the confirmed CLI/model/effort out to
            # every selected note, each in its own project repo with its own
            # in-progress linkage env. Ready notes were promoted before the
            # menu; pathless marks never enter this list.
            for note_id in multi_ids:
                entry = self._entry_by_id(note_id)
                if entry is None:
                    continue
                extra_env: dict[str, str] = {}
                if self.in_progress_store is not None:
                    extra_env = {
                        PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: entry.id,
                        PHRASE_AUTOMATION_NOTES_FILE_ENV: str(
                            self.in_progress_store.path
                        ),
                    }
                self._launch_agent_now(
                    self._agent_cli or "",
                    self._agent_model_flag,
                    effort,
                    entry.text,
                    self._resolve_agent_path_for_note(entry),
                    extra_env=extra_env,
                    entry=entry,
                )
            self.log_entry(
                "notes_mode.py__launch_agent_multi",
                count=len(multi_ids),
                harness=self._agent_cli,
            )
            self._agent_effort_flag = None
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        # Single-note send: ensure IP membership if the note only became
        # repo-ready mid-flow (project/repo picker) and promote was deferred.
        self._promote_agent_send_note_to_in_progress()
        self._launch_agent_now(
            self._agent_cli or "",
            self._agent_model_flag,
            effort,
            self._agent_note or "",
            self._agent_path,
            extra_env=self._agent_launch_extra_env(),
        )
        self._agent_effort_flag = None
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None


    def _send_saved_note_to_agent(self, note_id: str) -> RouteDecision:
        """Reopen the browse list on a just-saved note and start its agent send.

        Shares the browse list's Alt+Enter behavior instead of re-implementing
        it: todo/blocked notes go through
        :meth:`_promote_todo_to_in_progress_and_agent` (repo gate, promotion,
        then insta-send or selector), while a quick-add note already sitting in
        In Progress only needs the send half. Notes edited out of the done or
        history lists are never sent — there is nothing to launch for them.

        Args:
            note_id: Stable id of the note that was just written.

        Returns:
            The send flow's route decision, or a swallowed key when the note
            cannot be located in the active list.
        """
        self.enter_view(from_top=True, paginated=False)
        index = self._unified_index_for_note_id(note_id)
        if index is None:
            self.log_entry(
                "notes_mode.py__send_saved_note_missing", note_id=note_id
            )
            self.overlay.update(self._render_view())
            return False, None, None
        self.cursor = index
        self.revealed = max(self.revealed, index + 1)
        section = self._cursor_section()
        self.log_entry(
            "notes_mode.py__send_saved_note_to_agent",
            note_id=note_id,
            section=section,
        )
        entry = self._entry_at_unified_index(index)
        if entry is not None:
            gated = self._maybe_confirm_cannot_one_agent(
                [entry], resume="send_saved", note_id=note_id
            )
            if gated is not None:
                return gated
        if section in ("todo", "blocked"):
            # Nested promote also gates; keep a one-shot bypass so confirming
            # once on the compose-send path does not re-arm the same popup.
            self._cannot_one_agent_bypass = True
            return self._promote_todo_to_in_progress_and_agent()
        if self._note_has_full_agent_config(index) and self._entry_has_resolvable_repo(
            entry
        ):
            return self._alt_enter_instasend()
        return self._enter_agent_menu()

    def _agent_untagged_confirmation_line(self) -> str:
        """Return the in-overlay prompt for a pending untagged agent send.

        The prompt names the exact folder Alt+Enter would send to so the
        target is visible before confirming, and advertises Alt+R for
        changing it. With no folder known yet it says a folder must be
        chosen (Alt+Enter then opens the chooser).
        """
        pending = self._pending_agent_untagged
        preview = pending["preview"]
        folder = pending.get("folder") or "choose a folder"
        return _join_hint_segments(
            f"⚠ send «{preview}» to an uncategorized project?",
            f"→ {folder}",
            "enter-pick project",
            "alt+enter-send here",
            "alt+r-change folder",
            "esc-cancel",
        )

    def _show_agent_untagged_confirm_popup(self) -> None:
        """Render the pending untagged-send prompt in the centred popup overlay.

        Uses the same danger-coloured confirmation window as Shift+Del so an
        agent launch without a project tag is an explicit, deliberate choice.
        No-op when no popup overlay is wired (the inline footer prompt is the
        fallback).
        """
        if self.confirm_overlay is None or self._pending_agent_untagged is None:
            return
        self._show_confirmation_popup(self._agent_untagged_confirmation_line())

    def _promote_todo_to_in_progress_and_agent(self) -> RouteDecision:
        """Send the selected todo/blocked note to an agent, promoting when allowed.

        Promotion into ``in_progress_notes`` happens only when the note already
        has a resolvable project repository. Untagged notes and notes whose
        project has no tagged repo open the existing untagged-confirm / project
        (repo) picker **without** leaving their source collection, so Esc
        cancel leaves them where they were. Once a repo is assigned mid-flow,
        :meth:`_promote_agent_send_note_to_in_progress` moves the note.

        When the note already carries a complete stored agent config (saved via
        the **u** menu) **and** a resolvable repo, promotion is followed by the
        same insta-send path used for in-progress notes. Otherwise the
        interactive agent selector opens.

        The note leaves its row as it is promoted into the in-progress block,
        so the cursor is restored to the list row it sat on before the
        promotion (clamped to the new list length). The send flow captures the
        promoted note by stable id before the cursor moves, so launching the
        agent is unaffected.
        """
        old_cursor = min(self.cursor, max(len(self.notes) - 1, 0))
        entry = self._entry_at_unified_index(old_cursor)
        if entry is None:
            return False, None, None
        gated = self._maybe_confirm_cannot_one_agent(
            [entry], resume="promote_and_agent"
        )
        if gated is not None:
            return gated
        # Repo gate first: pathless / untagged notes must not land in IP while
        # the user is still being asked to tag a repository.
        if not self._entry_has_resolvable_repo(entry):
            self.log_entry(
                "notes_mode.py__send_skip_promote_no_repo",
                note_id=entry.id,
                project=entry.project or "",
            )
            return self._enter_agent_menu()
        has_full_config = self._note_has_full_agent_config(old_cursor)
        if self._promote_todo_to_in_progress() is None:
            return False, None, None
        # The agent flow records the note id from the current cursor before we
        # snap the cursor back; restoring afterwards keeps the user's list
        # position while leaving the agent menu pointed at the right note.
        result = (
            self._alt_enter_instasend()
            if has_full_config
            else self._enter_agent_menu()
        )
        self.cursor = min(old_cursor, max(len(self.notes) - 1, 0))
        self.revealed = max(self.revealed, min(len(self.notes), self.cursor + 1))
        # The insta-send path returns to the browse view; re-render so the
        # selection highlight lands back on the original row immediately. The
        # interactive agent-menu path (mode "agent") renders its own menu and
        # is unaffected by the restored browse cursor.
        if self.mode == "view":
            self.overlay.update(self._render_view())
        return result

    def _unblock_to_todo_then_agent(self) -> RouteDecision:
        """Move the selected blocked note to todo, then open the agent menu.

        The note leaves its row as it returns to the todo list, so the cursor
        is restored to the list row it sat on before the move (clamped to the
        new list length). The agent menu records the moved note by stable id
        before the cursor snaps back, so launching the agent is unaffected.
        """
        old_cursor = min(self.cursor, max(len(self.notes) - 1, 0))
        local = self._section_local_index()
        note_id = (
            self.blocked_entries[local].id if self.blocked_entries else None
        )
        self._unblock_to_todo_route()
        # The route keeps the cursor in the Blocked block; point it at the
        # moved note so the agent menu targets the right task.
        if note_id is not None:
            for index, entry in enumerate(self.entries):
                if entry.id == note_id:
                    self.cursor = self._in_progress_count() + index
                    break
        result = self._enter_agent_menu()
        self.cursor = min(old_cursor, max(len(self.notes) - 1, 0))
        self.revealed = max(self.revealed, min(len(self.notes), self.cursor + 1))
        return result

    def _promote_agent_send_note_to_in_progress(self) -> None:
        """Promote the interactive send-flow note once it passes the repo gate.

        Called when the user advances past project/repo selection with a
        resolvable path. Idempotent when the note is already in progress.
        Multi-select sends promote their ready subset up front and leave
        ``_agent_multi_ids`` set; this helper only moves the single-note
        ``_agent_note_id``.

        Returns:
            None.
        """
        note_id = self._agent_note_id
        if not note_id or self.in_progress_store is None:
            return
        # Multi-send already promoted its ready notes before opening the menu.
        if self._agent_multi_ids:
            return
        source = self._store_for_note_id(note_id)
        if source is None or source is self.in_progress_store:
            return
        self.log_entry(
            "notes_mode.py__promote_agent_send_note_to_in_progress",
            note_id=note_id,
        )
        self._promote_marked_to_in_progress([note_id])
