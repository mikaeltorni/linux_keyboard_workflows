"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_launch.py (SRP split): advance.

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


def _impl_NotesAgentLaunchMixin__focus_or_launch_session(self, note_id: str, session_id: str, tmux_name: str | None, path: str, env: dict[str, str] | None):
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
            _facade().SessionOpenJob(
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


def _impl_NotesAgentLaunchMixin__launch_session_batches(self, jobs: list[SessionOpenJob], *, background: bool=False):
    """Open sessions using their remembered display and project workspace/tile.

    This runs only on the session-open worker. Saved monitor lookup never
    blocks the input thread. Interactive opening groups workspaces; bulk
    opening waits for all windows before placing them without activation.

    Parameters: self - Notes controller; jobs - parsed reopen jobs;
        background - preserve the current workspace and focused window.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} jobs={object.__repr__(jobs)} background={background}")
    jobs = _facade().restore_session_monitor_choices(jobs)
    if background:
        self._launch_background_session_jobs(jobs)
        print(None)
        return

    pending: list[_facade().SessionOpenJob] = []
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
    batches = _facade().plan_workspace_batches(pending)
    print("notes_mode.py:agent_session_batches_planned", {'batches': len(batches), 'launching': len(pending), 'focused': len(jobs) - len(pending)})
    for batch in batches:
        self._launch_interactive_workspace_batch(batch.workspace, list(batch.jobs))

    print(None)


def _impl_NotesAgentLaunchMixin__launch_background_session_jobs(self, jobs: list[SessionOpenJob]):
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
    pending: list[_facade().SessionOpenJob] = []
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
            _facade().default_placement_monitor(job.monitor, logger=self.logger)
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
    tiled = _facade().tile_window_groups(
        [str(windows[job.note_id]) for job in jobs], logger=self.logger
    )
    self.log_entry(
        "notes_mode.py:agent_session_bulk_workspaces_tiled",
        window_count=len(jobs),
        tiled=tiled,
    )


def _impl_NotesAgentLaunchMixin__launch_interactive_workspace_batch(self, workspace: int | None, jobs: list[SessionOpenJob]):
    """Spawn and place an interactive group on its destination workspace.

    The bulk Ctrl+Shift+R path deliberately does not call this method:
    selecting a workspace here would change the operator's active desktop.

    Args:
        workspace: Shared destination workspace, or ``None`` to launch on
            whatever workspace is currently active.
        jobs: Jobs belonging to that workspace, in capture order.
    """
    if workspace is not None:
        switched = _facade().switch_to_workspace(workspace, logger=self.logger)
        self.log_entry(
            "notes_mode.py:agent_session_workspace_selected",
            workspace=workspace,
            switched=switched,
            count=len(jobs),
        )
    launched: list[_facade().SessionOpenJob] = []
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
        launch_monitor = _facade().default_placement_monitor(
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
        tiled = _facade().tile_window_group(window_id, logger=self.logger)
        self.log_entry(
            "notes_mode.py:agent_session_attach_window_tiled",
            workspace=workspace,
            monitor=monitor,
            window_id=window_id,
            tiled=tiled,
        )


def _impl_NotesAgentLaunchMixin__handoff_chat_to_agent(self, index: int):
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


def _impl_NotesAgentLaunchMixin__cannot_one_agent_confirmation_line(self):
    """Return the in-overlay prompt for a pending cannot-one-agent send.

    Names the marked note and states that it was flagged as not doable
    with one agent, so Enter is an explicit override.
    """
    pending = self._pending_cannot_one_agent or {}
    preview = pending.get("preview") or "this note"
    return _facade()._join_hint_segments(
        f"⚠ «{preview}» was marked as not doable with one agent — "
        "really send to an agent?",
        "enter-confirm",
        "esc-cancel",
    )


def _impl_NotesAgentLaunchMixin__cancel_dispatch_skills(self):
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


def _impl_NotesAgentLaunchMixin__clear_dispatch_prompt(self):
    """Drop all in-flight dispatch-run state (also clears the flow flag)."""
    self._dispatch_prompt_stage = None
    self._dispatch_prompt_catalog = []
    self._dispatch_prompt_skills = []
    self._dispatch_prompt_rows = []
    self._dispatch_prompt_projects = []
    self._dispatch_prompt_scoped = False
    self._dispatch_prompt_cursor = 0
    self._dispatch_prompt_editor.reset("")


def _impl_NotesAgentLaunchMixin__dispatch_prompt_row_count(self):
    """Return how many selectable rows the current stage shows."""
    if self._dispatch_prompt_stage == "projects":
        return len(self._dispatch_prompt_rows)
    return len(self._dispatch_prompt_catalog)


def _impl_NotesAgentLaunchMixin__advance_dispatch_prompt(self):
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


def _impl_NotesAgentLaunchMixin__change_agent_untagged_folder(self):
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
    chosen = _facade().uncategorized_send.pick_and_remember_folder(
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


def _impl_NotesAgentLaunchMixin__agent_launch_extra_env(self):
    """Return linkage env vars when launching from an in-progress note."""
    note_id = (self._agent_note_id or "").strip()
    if not note_id or self.in_progress_store is None:
        return {}
    if not any(entry.id == note_id for entry in self.in_progress_entries):
        return {}
    return {
        _facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: note_id,
        _facade().PHRASE_AUTOMATION_NOTES_FILE_ENV: str(self.in_progress_store.path),
    }


def _impl_NotesAgentLaunchMixin__build_agent_argv(self, cli: str, model_flag: str | None, effort_flag: str | None, note: str, image_paths: Iterable[str]=(), *, night_mode: bool=False):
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
        argv.extend(_facade().model_launch_args(option) if option is not None else ["--model", model_flag])
    elif model_flag and cli != "oa" and cli != "qa":
        argv.extend(_facade().model_launch_args(option) if option is not None else [model_flag])
    if effort_flag:
        argv.append(effort_flag)
    for image_path in image_paths:
        argv.extend(["--image", image_path])
    effective_night_mode = night_mode or note.endswith(_facade().NIGHT_MODE_PROMPT_SUFFIX)
    body = _facade().strip_night_mode_suffix(note) if effective_night_mode else note
    final_prompt = _facade()._agent_startup_prompt(body)
    if effective_night_mode:
        final_prompt = _facade().append_night_mode_suffix(final_prompt)
    argv.append(final_prompt)
    print(f"argv_len={len(argv)}")
    return argv


def _impl_NotesAgentLaunchMixin__agent_untagged_confirmation_line(self):
    """Return the in-overlay prompt for a pending untagged agent send.

    The prompt names the exact folder Alt+Enter would send to so the
    target is visible before confirming, and advertises Alt+R for
    changing it. With no folder known yet it says a folder must be
    chosen (Alt+Enter then opens the chooser).
    """
    pending = self._pending_agent_untagged
    preview = pending["preview"]
    folder = pending.get("folder") or "choose a folder"
    return _facade()._join_hint_segments(
        f"⚠ send «{preview}» to an uncategorized project?",
        f"→ {folder}",
        "enter-pick project",
        "alt+enter-send here",
        "alt+r-change folder",
        "esc-cancel",
    )


