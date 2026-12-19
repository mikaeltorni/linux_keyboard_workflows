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

from .notes_mode_agent_launch_advance import _impl_NotesAgentLaunchMixin__advance_dispatch_prompt, _impl_NotesAgentLaunchMixin__agent_launch_extra_env, _impl_NotesAgentLaunchMixin__agent_untagged_confirmation_line, _impl_NotesAgentLaunchMixin__build_agent_argv, _impl_NotesAgentLaunchMixin__cancel_dispatch_skills, _impl_NotesAgentLaunchMixin__cannot_one_agent_confirmation_line, _impl_NotesAgentLaunchMixin__change_agent_untagged_folder, _impl_NotesAgentLaunchMixin__clear_dispatch_prompt, _impl_NotesAgentLaunchMixin__dispatch_prompt_row_count, _impl_NotesAgentLaunchMixin__focus_or_launch_session, _impl_NotesAgentLaunchMixin__handoff_chat_to_agent, _impl_NotesAgentLaunchMixin__launch_background_session_jobs, _impl_NotesAgentLaunchMixin__launch_interactive_workspace_batch, _impl_NotesAgentLaunchMixin__launch_session_batches
from .notes_mode_agent_launch_launch import _impl_NotesAgentLaunchMixin__launch_agent, _impl_NotesAgentLaunchMixin__launch_agent_now, _impl_NotesAgentLaunchMixin__launch_dispatch_prompt, _impl_NotesAgentLaunchMixin__launch_retry, _impl_NotesAgentLaunchMixin__log_invalid_placement, _impl_NotesAgentLaunchMixin__maybe_confirm_cannot_one_agent, _impl_NotesAgentLaunchMixin__notify_agent_launch_failed, _impl_NotesAgentLaunchMixin__open_agent_session
from .notes_mode_agent_launch_place import _impl_NotesAgentLaunchMixin__place_session_window, _impl_NotesAgentLaunchMixin__promote_agent_send_note_to_in_progress, _impl_NotesAgentLaunchMixin__promote_todo_to_in_progress_and_agent, _impl_NotesAgentLaunchMixin__refresh_transfer_token_estimate_from_prompt, _impl_NotesAgentLaunchMixin__resolve_agent_path_for_note, _impl_NotesAgentLaunchMixin__run_transfer_launch, _impl_NotesAgentLaunchMixin__run_transfer_launch_fallback, _impl_NotesAgentLaunchMixin__save_dispatch_skills, _impl_NotesAgentLaunchMixin__send_marked_to_agent
from .notes_mode_agent_launch_send import _impl_NotesAgentLaunchMixin__send_agent_untagged_to_folder, _impl_NotesAgentLaunchMixin__send_saved_note_to_agent, _impl_NotesAgentLaunchMixin__session_placement, _impl_NotesAgentLaunchMixin__show_agent_untagged_confirm_popup, _impl_NotesAgentLaunchMixin__show_cannot_one_agent_confirm_popup, _impl_NotesAgentLaunchMixin__spawn_session_attach, _impl_NotesAgentLaunchMixin__stay_in_transfer_after_model_edit, _impl_NotesAgentLaunchMixin__toggle_dispatch_prompt_row, _impl_NotesAgentLaunchMixin__unblock_to_todo_then_agent, _impl_NotesAgentLaunchMixin__wait_for_session_window, _impl_NotesAgentLaunchMixin__wait_for_session_windows



class NotesAgentLaunchMixin:
    """Agent send/launch behavior mixed into :class:`NotesModeController`."""
    def _notify_agent_launch_failed(self, message: str):
        return _impl_NotesAgentLaunchMixin__notify_agent_launch_failed(self, message)
    def _open_agent_session(self, index: int):
        return _impl_NotesAgentLaunchMixin__open_agent_session(self, index)
    def _session_placement(self, note_id: str, env: dict[str, str] | None):
        return _impl_NotesAgentLaunchMixin__session_placement(self, note_id, env)
    def _log_invalid_placement(self, field: str, raw: str, note_id: str):
        return _impl_NotesAgentLaunchMixin__log_invalid_placement(self, field, raw, note_id)
    def _focus_or_launch_session(self, note_id: str, session_id: str, tmux_name: str | None, path: str, env: dict[str, str] | None):
        return _impl_NotesAgentLaunchMixin__focus_or_launch_session(self, note_id, session_id, tmux_name, path, env)
    def _wait_for_session_window(self, note_id: str, tmux_name: str | None, *, attempts: int=100, delay: float=0.1):
        return _impl_NotesAgentLaunchMixin__wait_for_session_window(self, note_id, tmux_name, attempts=attempts, delay=delay)
    def _launch_session_batches(self, jobs: list[SessionOpenJob], *, background: bool=False):
        return _impl_NotesAgentLaunchMixin__launch_session_batches(self, jobs, background=background)
    def _launch_background_session_jobs(self, jobs: list[SessionOpenJob]):
        return _impl_NotesAgentLaunchMixin__launch_background_session_jobs(self, jobs)
    def _launch_interactive_workspace_batch(self, workspace: int | None, jobs: list[SessionOpenJob]):
        return _impl_NotesAgentLaunchMixin__launch_interactive_workspace_batch(self, workspace, jobs)
    def _spawn_session_attach(self, job: SessionOpenJob):
        return _impl_NotesAgentLaunchMixin__spawn_session_attach(self, job)
    def _wait_for_session_windows(self, jobs: list[SessionOpenJob], *, attempts: int=100, delay: float=0.1):
        return _impl_NotesAgentLaunchMixin__wait_for_session_windows(self, jobs, attempts=attempts, delay=delay)
    def _place_session_window(self, window_id: str, *, workspace: int | None, monitor: int | None, tile: str | None, background: bool=False):
        return _impl_NotesAgentLaunchMixin__place_session_window(self, window_id, workspace=workspace, monitor=monitor, tile=tile, background=background)
    def _handoff_chat_to_agent(self, index: int):
        return _impl_NotesAgentLaunchMixin__handoff_chat_to_agent(self, index)
    def _launch_retry(self):
        return _impl_NotesAgentLaunchMixin__launch_retry(self)
    def _cannot_one_agent_confirmation_line(self):
        return _impl_NotesAgentLaunchMixin__cannot_one_agent_confirmation_line(self)
    def _show_cannot_one_agent_confirm_popup(self):
        return _impl_NotesAgentLaunchMixin__show_cannot_one_agent_confirm_popup(self)
    def _maybe_confirm_cannot_one_agent(self, entries: list, *, resume: str, note_id: str | None=None):
        return _impl_NotesAgentLaunchMixin__maybe_confirm_cannot_one_agent(self, entries, resume=resume, note_id=note_id)
    def _send_marked_to_agent(self):
        return _impl_NotesAgentLaunchMixin__send_marked_to_agent(self)
    def _save_dispatch_skills(self):
        return _impl_NotesAgentLaunchMixin__save_dispatch_skills(self)
    def _cancel_dispatch_skills(self):
        return _impl_NotesAgentLaunchMixin__cancel_dispatch_skills(self)
    def _clear_dispatch_prompt(self):
        return _impl_NotesAgentLaunchMixin__clear_dispatch_prompt(self)
    def _dispatch_prompt_row_count(self):
        return _impl_NotesAgentLaunchMixin__dispatch_prompt_row_count(self)
    def _toggle_dispatch_prompt_row(self):
        return _impl_NotesAgentLaunchMixin__toggle_dispatch_prompt_row(self)
    def _advance_dispatch_prompt(self):
        return _impl_NotesAgentLaunchMixin__advance_dispatch_prompt(self)
    def _launch_dispatch_prompt(self):
        return _impl_NotesAgentLaunchMixin__launch_dispatch_prompt(self)
    def _refresh_transfer_token_estimate_from_prompt(self):
        return _impl_NotesAgentLaunchMixin__refresh_transfer_token_estimate_from_prompt(self)
    def _stay_in_transfer_after_model_edit(self):
        return _impl_NotesAgentLaunchMixin__stay_in_transfer_after_model_edit(self)
    def _run_transfer_launch(self, *, note_id: str, note_text: str, worktree: str, user_prompt: str, session_id: str | None, compact: bool, harness: str | None, model: str | None, effort: str | None, notes_file: str | None):
        return _impl_NotesAgentLaunchMixin__run_transfer_launch(self, note_id=note_id, note_text=note_text, worktree=worktree, user_prompt=user_prompt, session_id=session_id, compact=compact, harness=harness, model=model, effort=effort, notes_file=notes_file)
    def _run_transfer_launch_fallback(self, *, note_id: str, note_text: str, worktree: str, user_prompt: str, transcript: str | None, compact_body: str | None, compact: bool, harness: str | None, model: str | None, effort: str | None, notes_file: str | None):
        return _impl_NotesAgentLaunchMixin__run_transfer_launch_fallback(self, note_id=note_id, note_text=note_text, worktree=worktree, user_prompt=user_prompt, transcript=transcript, compact_body=compact_body, compact=compact, harness=harness, model=model, effort=effort, notes_file=notes_file)
    def _change_agent_untagged_folder(self):
        return _impl_NotesAgentLaunchMixin__change_agent_untagged_folder(self)
    def _send_agent_untagged_to_folder(self):
        return _impl_NotesAgentLaunchMixin__send_agent_untagged_to_folder(self)
    def _resolve_agent_path_for_note(self, entry: NoteEntry | None):
        return _impl_NotesAgentLaunchMixin__resolve_agent_path_for_note(self, entry)
    def _agent_launch_extra_env(self):
        return _impl_NotesAgentLaunchMixin__agent_launch_extra_env(self)
    def _build_agent_argv(self, cli: str, model_flag: str | None, effort_flag: str | None, note: str, image_paths: Iterable[str]=(), *, night_mode: bool=False):
        return _impl_NotesAgentLaunchMixin__build_agent_argv(self, cli, model_flag, effort_flag, note, image_paths, night_mode=night_mode)
    def _launch_agent_now(self, cli: str, model_flag: str | None, effort_flag: str | None, note: str, path: str | None, extra_env: dict[str, str] | None=None, entry: NoteEntry | None=None, allow_worktree_path: bool=False):
        return _impl_NotesAgentLaunchMixin__launch_agent_now(self, cli, model_flag, effort_flag, note, path, extra_env, entry, allow_worktree_path)
    def _launch_agent(self):
        return _impl_NotesAgentLaunchMixin__launch_agent(self)
    def _send_saved_note_to_agent(self, note_id: str):
        return _impl_NotesAgentLaunchMixin__send_saved_note_to_agent(self, note_id)
    def _agent_untagged_confirmation_line(self):
        return _impl_NotesAgentLaunchMixin__agent_untagged_confirmation_line(self)
    def _show_agent_untagged_confirm_popup(self):
        return _impl_NotesAgentLaunchMixin__show_agent_untagged_confirm_popup(self)
    def _promote_todo_to_in_progress_and_agent(self):
        return _impl_NotesAgentLaunchMixin__promote_todo_to_in_progress_and_agent(self)
    def _unblock_to_todo_then_agent(self):
        return _impl_NotesAgentLaunchMixin__unblock_to_todo_then_agent(self)
    def _promote_agent_send_note_to_in_progress(self):
        return _impl_NotesAgentLaunchMixin__promote_agent_send_note_to_in_progress(self)
