"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_launch.py (SRP split): launch.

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


def _impl_NotesAgentLaunchMixin__notify_agent_launch_failed(self, message: str):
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


def _impl_NotesAgentLaunchMixin__open_agent_session(self, index: int):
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


def _impl_NotesAgentLaunchMixin__log_invalid_placement(self, field: str, raw: str, note_id: str):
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


def _impl_NotesAgentLaunchMixin__launch_retry(self):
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
        entry, prompt_text=_facade().build_retry_prompt(entry.text, extra_context)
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


def _impl_NotesAgentLaunchMixin__maybe_confirm_cannot_one_agent(self, entries: list, *, resume: str, note_id: str | None=None):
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


def _impl_NotesAgentLaunchMixin__launch_dispatch_prompt(self):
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
        prompt = _facade()._prepend_dispatch_skills(
            _facade()._dispatch_prompt_body(project.name, path, context), skills, cli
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


def _impl_NotesAgentLaunchMixin__launch_agent_now(self, cli: str, model_flag: str | None, effort_flag: str | None, note: str, path: str | None, extra_env: dict[str, str] | None=None, entry: NoteEntry | None=None, allow_worktree_path: bool=False):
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
        (extra_env or {}).get(_facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV)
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
            and _facade().os.path.isdir(launch_entry.agent_worktree)
        ):
            # Assigned WIP worktree: append the continue-from-WIP prompt.
            launch_note = launch_note + _facade()._wip_worktree_prompt(
                launch_entry.agent_worktree
            )
    elif path and not allow_worktree_path:
        # No note entry: still refuse to start under the shared store when
        # the caller handed us a .worktrees path without an assignment.
        path = _facade().resolve_default_project_checkout(path)
    # Dispatch skills: the note's picked skills lead the prompt so the
    # agent loads them before reading the task. Rendered per harness by
    # ``skill_invocation`` (slash command for Claude-family CLIs, plain
    # instruction for the codex family) and prepended here so every launch
    # path that routes through this method inherits the behaviour.
    if launch_entry is not None and launch_entry.dispatch_skills:
        launch_note = _facade()._prepend_dispatch_skills(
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
        _facade().available_codex_instance(self._effective_codex_instance(launch_entry))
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
            _facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV, ""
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
                launch_env.pop(_facade().ACC_CODEX_INSTANCE_ENV, None)
        else:
            launch_env = dict(launch_env or {})
            launch_env[_facade().ACC_CODEX_INSTANCE_ENV] = str(codex_instance)
    try:
        self.agent_launcher(argv, path or self.projects_root, launch_env)
    except Exception as error:  # pragma: no cover - defensive
        if self.logger is not None:
            self.logger.error(
                "notes_mode.py:_launch_agent_failed", error=str(error)
            )
    print(None)


def _impl_NotesAgentLaunchMixin__launch_agent(self):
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
            _facade()._worktree_agent_prompt(worktree_path),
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
                    _facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: entry.id,
                    _facade().PHRASE_AUTOMATION_NOTES_FILE_ENV: str(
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


