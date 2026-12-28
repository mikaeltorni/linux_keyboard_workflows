"""Silent adapters for native send and placement operations."""
from __future__ import annotations

from ..lazy_facade import facade_loader
from ..native import review_module
from ..notes.notes_store import NoteEntry
from ..notes.worktree_transfer import build_transfer_prompt

_facade = facade_loader(__package__, "notes_mode_agent_launch")


def _impl_NotesAgentLaunchMixin__place_session_window(self, window_id: str, *, workspace: int | None, monitor: int | None, tile: str | None, background: bool=False):
    """Place a Kitty XID; return whether it was interactively activated.

    ``background`` preserves focus, including workspace-only placements.

    Parameters: self - controller; window_id - platform window; workspace - destination workspace; monitor - display number; tile - tile mode; background - preserve focus.
    Returns: whether the window was activated.
    """
    return review_module().notes_place_session_window(
        self, _facade(), window_id, workspace, monitor, tile, background
    )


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

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_send_marked_to_agent(self)


def _impl_NotesAgentLaunchMixin__save_dispatch_skills(self):
    """Persist the picked skills onto the note and return to the browse view.

    The note is located by its stable id so a list that re-sorted while the
    picker was open still writes to the right row.

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_save_dispatch_skills(self)


def _impl_NotesAgentLaunchMixin__refresh_transfer_token_estimate_from_prompt(self):
    """Update context-fill estimate from free-text only (hotkey-safe).

    Never calls tmux; scrollback capture belongs on the background launch
    path. When a prior async capture filled ``_transfer_transcript_preview``
    that size is included, but nothing captures here.

    Parameters: self - controller.
    Returns: None.
    """
    return review_module().notes_refresh_transfer_token_estimate_from_prompt(self, _facade())


def _impl_NotesAgentLaunchMixin__run_transfer_launch(self, *, note_id: str, note_text: str, worktree: str, user_prompt: str, session_id: str | None, compact: bool, harness: str | None, model: str | None, effort: str | None, notes_file: str | None):
    """Background: invoke ACC transfer (capture+compact owned by ACC).

    Must never run on the grabbed evdev hotkey thread. Production path
    hands ``--session-id`` / ``--compact`` to ACC and does **not**
    pre-compact locally (avoids double-compact and fail-closed before
    ACC's OpenRouter path runs). Local capture/compact only when the
    ACC binary is missing (fallback launcher).

    Parameters: self - controller; note_id - note identity; note_text - source task; worktree - checkout path; user_prompt - transfer guidance; session_id - ACC session; compact - summarize transcript; harness - launcher; model - model choice; effort - reasoning level; notes_file - task store path.
    Returns: None.
    """
    fields = {
        "note_id": note_id,
        "note_text": note_text,
        "worktree": worktree,
        "user_prompt": user_prompt,
        "session_id": session_id,
        "compact": compact,
        "harness": harness,
        "model": model,
        "effort": effort,
        "notes_file": notes_file,
    }
    return review_module().notes_run_transfer_launch(self, _facade(), fields)


def _impl_NotesAgentLaunchMixin__run_transfer_launch_fallback(self, *, note_id: str, note_text: str, worktree: str, user_prompt: str, transcript: str | None, compact_body: str | None, compact: bool, harness: str | None, model: str | None, effort: str | None, notes_file: str | None):
    """Launch a transfer locally when ACC is unavailable.

    Parameters: self - controller; note_id - note identifier; note_text - source note;
        worktree - target path; user_prompt - guidance; transcript - captured transcript;
        compact_body - compacted transcript; compact - compaction flag; harness - launcher;
        model - selected model; effort - requested reasoning; notes_file - notes path.
    Returns: None.
    """
    fields = {
        "note_id": note_id,
        "note_text": note_text,
        "worktree": worktree,
        "user_prompt": user_prompt,
        "transcript": transcript,
        "compact_body": compact_body,
        "compact": compact,
        "harness": harness,
        "model": model,
        "effort": effort,
        "notes_file": notes_file,
    }
    return review_module().notes_run_transfer_launch_fallback(
        self, _facade(), fields, build_transfer_prompt
    )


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

    Parameters: self - controller; entry - selected note.
    Returns: effective working directory.
    """
    return review_module().notes_resolve_agent_path_for_note(self, _facade(), entry)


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

    Parameters: self - controller.
    Returns: key routing decision.
    """
    return review_module().notes_promote_todo_to_in_progress_and_agent(self)


def _impl_NotesAgentLaunchMixin__promote_agent_send_note_to_in_progress(self):
    """Promote the interactive send-flow note once it passes the repo gate.

    Called when the user advances past project/repo selection with a
    resolvable path. Idempotent when the note is already in progress.
    Multi-select sends promote their ready subset up front and leave
    ``_agent_multi_ids`` set; this helper only moves the single-note
    ``_agent_note_id``.

    Parameters: self - controller.
    Returns: None.
    """
    return review_module().notes_promote_agent_send_note_to_in_progress(self)
