"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_launch.py (SRP split): place.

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


def _impl_NotesAgentLaunchMixin__place_session_window(self, window_id: str, *, workspace: int | None, monitor: int | None, tile: str | None, background: bool=False):
    """Place a Kitty XID; return whether it was interactively activated.

    ``background`` preserves focus, including workspace-only placements.
    """
    if workspace is not None:
        _facade().move_window_to_workspace(window_id, workspace, logger=self.logger)
    if monitor is not None or tile is not None:
        _facade().apply_workspace_monitor_placement(
            [window_id],
            monitor=monitor,
            tile=tile,
            activate=_facade().activate_window,
            logger=self.logger,
        )
    if background:
        return False
    return _facade().activate_window(window_id, logger=self.logger)


def _impl_NotesAgentLaunchMixin__send_marked_to_agent(self):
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


def _impl_NotesAgentLaunchMixin__save_dispatch_skills(self):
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


def _impl_NotesAgentLaunchMixin__refresh_transfer_token_estimate_from_prompt(self):
    """Update context-fill estimate from free-text only (hotkey-safe).

    Never calls tmux; scrollback capture belongs on the background launch
    path. When a prior async capture filled ``_transfer_transcript_preview``
    that size is included, but nothing captures here.
    """
    parts = [self._transfer_editor.buffer]
    if self._transfer_transcript_preview:
        parts.append(self._transfer_transcript_preview)
    self._transfer_token_estimate = _facade().estimate_transfer_tokens(
        "\n".join(part for part in parts if part)
    )


def _impl_NotesAgentLaunchMixin__run_transfer_launch(self, *, note_id: str, note_text: str, worktree: str, user_prompt: str, session_id: str | None, compact: bool, harness: str | None, model: str | None, effort: str | None, notes_file: str | None):
    """Background: invoke ACC transfer (capture+compact owned by ACC).

    Must never run on the grabbed evdev hotkey thread. Production path
    hands ``--session-id`` / ``--compact`` to ACC and does **not**
    pre-compact locally (avoids double-compact and fail-closed before
    ACC's OpenRouter path runs). Local capture/compact only when the
    ACC binary is missing (fallback launcher).
    """
    binary = _facade().resolve_acc_binary() or "agent-command-center"
    argv = _facade().build_acc_transfer_argv(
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
    result = _facade().invoke_acc_transfer(argv)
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
        compact_body = _facade().compact_transcript_text(transcript)
    allowed, reason = _facade().transfer_launch_allowed(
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


def _impl_NotesAgentLaunchMixin__run_transfer_launch_fallback(self, *, note_id: str, note_text: str, worktree: str, user_prompt: str, transcript: str | None, compact_body: str | None, compact: bool, harness: str | None, model: str | None, effort: str | None, notes_file: str | None):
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
        transcript_path = _facade().package_transcript_markdown(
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
        _facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: note_id,
    }
    if notes_file:
        extra_env[_facade().PHRASE_AUTOMATION_NOTES_FILE_ENV] = notes_file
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


def _impl_NotesAgentLaunchMixin__resolve_agent_path_for_note(self, entry: NoteEntry | None):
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
        and _facade().os.path.isdir(entry.agent_worktree)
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
        if project is not None and project.path and _facade().os.path.isdir(project.path):
            resolved = _facade().resolve_default_project_checkout(project.path)
            path_source = (
                "project_normalized_from_worktree"
                if _facade().is_under_shared_worktrees_store(project.path)
                and resolved != _facade().os.path.abspath(_facade().os.path.expanduser(project.path))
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
    if folder and _facade().os.path.isdir(folder):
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


def _impl_NotesAgentLaunchMixin__promote_todo_to_in_progress_and_agent(self):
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


def _impl_NotesAgentLaunchMixin__promote_agent_send_note_to_in_progress(self):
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


