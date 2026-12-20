"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_launch.py (SRP split): send.

The facade notes_mode_agent_launch.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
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

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_agent_launch (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_agent_launch module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_agent_launch')


def _impl_NotesAgentLaunchMixin__session_placement(self, note_id: str, env: dict[str, str] | None):
    """Resolve a note's workspace/monitor/tile from its launch environment.

    Args:
        note_id: In-progress note id, used for log context.
        env: Launch env captured for the note, or ``None``.

    Returns:
        ``(workspace, monitor, tile)``; invalid stored values are dropped
        after a warning so one bad field never blocks the reopen.
    """
    return _facade().parse_placement(env, note_id=note_id, on_invalid=self._log_invalid_placement)


def _impl_NotesAgentLaunchMixin__wait_for_session_window(self, note_id: str, tmux_name: str | None, *, attempts: int=100, delay: float=0.1):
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
            _facade().time.sleep(delay)
    if self.logger is not None:
        self.logger.warn(
            "notes_mode.py:agent_session_attach_window_timeout",
            note_id=note_id,
            tmux=current_tmux or "",
            attempts=attempts,
        )
    return 0


def _impl_NotesAgentLaunchMixin__spawn_session_attach(self, job: SessionOpenJob):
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
        launch_env[_facade().SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV] = "1"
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


def _impl_NotesAgentLaunchMixin__wait_for_session_windows(self, jobs: list[SessionOpenJob], *, attempts: int=100, delay: float=0.1):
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
            _facade().time.sleep(delay)
    for job in jobs:
        if job.note_id not in resolved and self.logger is not None:
            self.logger.warn(
                "notes_mode.py:agent_session_attach_window_timeout",
                note_id=job.note_id,
                tmux=current_tmux[job.note_id] or "",
                attempts=attempts,
            )
    return resolved


def _impl_NotesAgentLaunchMixin__show_cannot_one_agent_confirm_popup(self):
    """Render the cannot-one-agent confirmation in the danger-red popup.

    No-op when no popup overlay is wired (the inline footer prompt is the
    fallback, same family as Shift+Del).
    """
    if self.confirm_overlay is None or self._pending_cannot_one_agent is None:
        return
    self._show_confirmation_popup(self._cannot_one_agent_confirmation_line())


def _impl_NotesAgentLaunchMixin__toggle_dispatch_prompt_row(self):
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


def _impl_NotesAgentLaunchMixin__stay_in_transfer_after_model_edit(self):
    """Keep transfer mode after Alt model chords re-render the browse list.

    The shared model-cycle helpers switch ``mode`` back to ``view`` and
    redraw the list; restore transfer mode and refresh the transfer
    overlay so the user keeps the continue prompt with updated
    harness/model/effort visible.
    """
    self.mode = "transfer"
    self.overlay.update(self._render_transfer())
    return False, None, None


def _impl_NotesAgentLaunchMixin__send_agent_untagged_to_folder(self):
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
        folder = _facade().uncategorized_send.pick_and_remember_folder(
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


def _impl_NotesAgentLaunchMixin__send_saved_note_to_agent(self, note_id: str):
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


def _impl_NotesAgentLaunchMixin__show_agent_untagged_confirm_popup(self):
    """Render the pending untagged-send prompt in the centred popup overlay.

    Uses the same danger-coloured confirmation window as Shift+Del so an
    agent launch without a project tag is an explicit, deliberate choice.
    No-op when no popup overlay is wired (the inline footer prompt is the
    fallback).
    """
    if self.confirm_overlay is None or self._pending_agent_untagged is None:
        return
    self._show_confirmation_popup(self._agent_untagged_confirmation_line())


def _impl_NotesAgentLaunchMixin__unblock_to_todo_then_agent(self):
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


