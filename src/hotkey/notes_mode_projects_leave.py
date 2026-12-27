"""Project menu adapters for the native hotkey controller."""
from __future__ import annotations

from ..native import review_module
from ..notes.project_system_prompt import ProjectPromptResult
from ..notes.notes_store import ProjectEntry
from ..notes.project_export import ProjectExportCompressResult
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_projects")


def _impl_NotesProjectsMixin__project_metrics_name(self, project: ProjectEntry):
    """Return a project name with its star and fork count indicators.

    Projects without a linked repository show only their name. Linked
    repositories use ``?`` until statistics become available. Keeping this
    in one helper makes every project row use the same indicator order and
    spacing.

    Parameters: self - notes controller; project - catalog entry.
    Returns: formatted text.
    """
    return review_module().notes_project_metrics_name(_facade(), self, project)


def _impl_NotesProjectsMixin__project_metrics_for_name(self, name: str):
    """Decorate a stored project name in secondary screens when it still exists.

    Parameters: self - notes controller; name - stored display name.
    Returns: formatted text.
    """
    return review_module().notes_project_metrics_for_name(self, name)


def _impl_NotesProjectsMixin__project_marker(self, project_id: str | None):
    """Return the colored-square marker prefix for a tagged note row.

    Parameters: self - notes controller; project_id - stable project identity.
    Returns: formatted text.
    """
    return review_module().notes_project_marker(_facade(), self, project_id)


def _impl_NotesProjectsMixin__pick_project_merge_destination(self):
    """Advance from destination pick to the Enter/Esc confirmation popup.

    The highlighted project becomes the destination. Selecting the source
    itself is rejected without opening the popup.

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    return review_module().notes_pick_project_merge_destination(self)


def _impl_NotesProjectsMixin__project_export_stores(self, *, full_history: bool=False):
    """Return the ordered status→store map used for project exports.

    Active task lists and the done list are always included so an export
    covers current and completed work. When ``full_history`` is True (the
    Ctrl+I raw path), the used/pasted history store is appended so the
    document is the whole project history without LLM filtering.

    Parameters: self - notes controller; full_history - include history store.
    Returns: ordered status stores.
    """
    return review_module().notes_project_export_stores(self, full_history)


def _impl_NotesProjectsMixin__project_export_error_message(result: ProjectExportCompressResult | None, clipboard_success: bool | None):
    """Return one concise user-facing project-export failure.

    Parameters: result - service result; clipboard_success - clipboard write status.
    Returns: formatted text.
    """
    return review_module().notes_project_error_message(_facade(), result, clipboard_success, False)


def _impl_NotesProjectsMixin__project_prompt_error_message(result: ProjectPromptResult):
    """Return one concise user-facing project-prompt failure.

    Parameters: result - service result.
    Returns: formatted text.
    """
    return review_module().notes_project_error_message(_facade(), result, None, True)


def _impl_NotesProjectsMixin__leave_project_menu(self):
    """Return from the project submenu to wherever it was opened from.

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    review_module().notes_leave_project_menu(self)
    return False, None, None


def _impl_NotesProjectsMixin__project_completion_line(self, project_id: str | None):
    """Return a completion bar for one project when it has tagged notes.

    Used by the project selector and config submenus so the user sees how
    much of a project is done while tagging or editing it. Projects with no
    tagged notes yet return an empty string — a hollow ``0% 0/0`` bar used
    to reserve a full row between the list and the hint for no reason
    (every project row already carries its own compact gauge).

    Parameters: self - notes controller; project_id - stable project identity.
    Returns: formatted text.
    """
    return review_module().notes_project_gauge(_facade(), self, project_id, False)


def _impl_NotesProjectsMixin__project_menu_gauge(self, project_id: str):
    """Return the compact per-row completion gauge for the project submenu.

    Every project row in the selector carries its own bar so the whole
    portfolio can be compared at a glance instead of only the one row the
    cursor happens to sit on (that one still gets the wider
    :meth:`_project_completion_line` with its ``done/total`` counts).
    Projects with no tagged notes yet render an empty bar at ``0% 0/0``
    rather than nothing, keeping every row the same shape so the names stay
    aligned. The ``done/total`` counts trail the percentage exactly as they
    do on the footer line, so a row reading ``80% 80/100`` says both how
    far along the project is and how much work it actually holds — 80% of
    five notes and 80% of a hundred are very different things.

    Parameters: self - notes controller; project_id - stable project identity.
    Returns: formatted text.
    """
    return review_module().notes_project_gauge(_facade(), self, project_id, True)


def _impl_NotesProjectsMixin__project_completion_rows(self):
    """Return completion-footer rows including primary-branch pending counts.

    Hidden projects are excluded here so they disappear from the bottom
    completion footer on the main notes browse list while still being
    listed (dimmed) in the project submenu. Their 1-10 quick-assign slot
    is preserved by non-hidden projects so the digits the footer shows
    match the slot keys (S+digit, Ctrl+digit). Completion is read once
    from the shared store so the footer and the project submenu agree on
    the numbers. A project with no tagged notes yet still appears at 0%
    so its bar is visible from the moment it is created.

    Each row is ``(slot, name, hex, percent, done, total, unpushed, label,
    commit_age, diff_added, diff_removed, dirty_worktrees)`` where
    ``unpushed`` is the primary-branch local-only commit
    count for the project's tagged repository path (or ``None`` when
    pathless / unavailable), ``label`` is the project's optional external
    tag rendered left of the square, ``commit_age`` is the seconds since the
    project repo's last commit (``None`` when pathless / unavailable), and
    ``diff_added``/``diff_removed`` are the lines added/removed in that
    checkout's uncommitted diff (``None`` when pathless / unavailable).
    ``dirty_worktrees`` is the number of checkouts carrying those changes.
    Positive unpushed counts become trailing ``(N)`` markers via
    :func:`format_completion_footer` (which also reads ``commit_age`` for
    the trailing age marker and the diff pair for the trailing
    ``+A/-R`` marker). Git fields are read with ``peek`` and only scheduled
    with ``prime``, so a cold browse open never blocks on Git.

    Parameters: self - notes controller.
    Returns: ordered footer rows with hidden projects omitted and primary-only commit badges.
    """
    return review_module().notes_project_completion_rows(_facade(), self)


def _impl_NotesProjectsMixin__project_completion_snapshot(self):
    """Return project completion without rereading the notes file per key.

    The active-list renderer runs on the evdev thread and is called for every
    Up/Down autorepeat. ``NotesStore.project_completion`` parses the shared
    JSON document, so doing that directly in the renderer turns a sustained
    key hold into synchronous disk work. The snapshot is invalidated by
    :meth:`_reload_active_lists`; a changed project-id set or notes-file
    metadata token also forces a refresh for project menus and concurrent
    checkouts that change the document without a list reload.

    Parameters: self - notes controller.
    Returns: completion counts by project.
    """
    return review_module().notes_project_completion_snapshot(self)


def _impl_NotesProjectsMixin__project_completion_file_token_value(self):
    """Return a cheap change token for the shared notes document.

    A notes file can be updated by another checkout while this menu remains
    open. Checking metadata preserves live completion updates without
    reparsing JSON for every key repeat; an unavailable file simply leaves
    the current snapshot in place until the next explicit list reload.

    Parameters: self - notes controller.
    Returns: modification time and size or None.
    """
    return review_module().notes_project_completion_file_token_value(self)


def _impl_NotesProjectsMixin__project_delete_confirmation_line(self):
    """Return the type-name prompt for a pending project-definition delete.

    Instructs the user to retype the exact project name; wrong or empty
    Enter is a silent failed confirmation (the prompt stays open).

    Parameters: self - notes controller.
    Returns: formatted text.
    """
    return review_module().notes_project_delete_confirmation_line(_facade(), self)


def _impl_NotesProjectsMixin__leave_group_menu(self):
    """Return from the group submenu to the browse list.

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    review_module().notes_leave_group_menu(self)
    return False, None, None


def _impl_NotesProjectsMixin__leave_project_repo(self):
    """Return from the repo picker to the project or agent project stage.

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    return review_module().notes_leave_project_repo(self)


def _impl_NotesProjectsMixin__on_visibility_cache_update(self):
    """Schedule one coalesced repaint after visibility or GitHub counts land.

    Invoked off the hotkey thread. Several repositories can finish
    together, so this does not render here. The shared timer repaints the
    open projects menu or the browse list, and leaves every other mode
    alone.

    Parameters: self - the notes controller.
    Returns: None.
    """
    return review_module().notes_on_visibility_cache_update(self)
