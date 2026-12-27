"""Project menu adapters for the native hotkey controller."""
from __future__ import annotations

from ..native import review_module
from ..notes.project_system_prompt import ProjectPromptResult
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_projects")


def _impl_NotesProjectsMixin__arm_project_merge(self):
    """Arm merge for the highlighted project and enter destination-pick.

    Requires at least two projects so a distinct destination exists. Esc
    cancels; Enter on a different project opens the confirmation popup.

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    review_module().notes_arm_project_merge(self)
    return False, None, None


def _impl_NotesProjectsMixin__cancel_project_merge(self):
    """Abort a pending project merge without changing the notes document.

    Always restores ``mode`` to the projects submenu so a cancelled confirm
    cannot leave the controller on a different mode while the projects
    menu is painted (e.g. if a global shortcut ever slipped through).

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    review_module().notes_cancel_project_merge(self)
    return False, None, None


def _impl_NotesProjectsMixin__arm_project_delete(self):
    """Arm the red type-name confirmation for the highlighted project.

    Projects menu only: plain Delete no longer untags the note. The user
    must retype the project's stored name and press Enter; mismatch or empty
    input leaves the confirmation open and the project untouched.

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    review_module().notes_arm_project_delete(self)
    return False, None, None


def _impl_NotesProjectsMixin__copy_project_prompt_body_to_clipboard(self, result: ProjectPromptResult):
    """Copy a successful prompt's marker-free body to the system clipboard.

    Intended to run only on the project-prompt worker (or any non-hotkey
    path). Failures and missing clipboard helpers leave the clipboard
    untouched and never invent content.

    Parameters: self - notes controller; result - service result.
    Returns: None.
    """
    return review_module().notes_copy_project_prompt_body_to_clipboard(self, result)


def _impl_NotesProjectsMixin__assign_project(self, project_id: str | None):
    """Tag the target note (or compose draft) and leave the submenu.

    Parameters: self - notes controller; project_id - stable project identity.
    Returns: key routing decision.
    """
    return review_module().notes_assign_project(self, project_id)


def _impl_NotesProjectsMixin__assign_project_by_slot(self, slot: int, sweep_code: int):
    """Tag the selected note with the project in a quick-assign slot.

    Pressing the slot's number directly on the browse list mirrors the
    p-then-number submenu shortcut; pressing it again on a note already
    carrying that tag clears it. Left Ctrl (or plain digit) uses indices
    0–9; Right Ctrl alone uses 10–19 (see :func:`project_quick_assign_slot`).
    The held key arms hold-to-sweep so ↑/↓ replicate the resulting tag onto
    neighboring notes until release.

    The list re-renders and the selection follows the tagged note by
    stable id: a project change re-sorts the list (and can drop the note
    out of a tight project filter), so keeping the old row index would
    make it look like the note vanished or select a neighbor.

    Parameters: self - notes controller; slot - zero-based shortcut slot; sweep_code - held key code.
    Returns: key routing decision.
    """
    review_module().notes_assign_project_by_slot(_facade(), self, slot, sweep_code)
    return False, None, None


def _impl_NotesProjectsMixin__assign_compose_project_by_slot(self, slot: int):
    """Tag the compose draft with the project in a quick-assign slot.

    Pressing Left Ctrl plus the slot's number while composing tags projects
    1–10; Right Ctrl alone tags 11–20 (absolute zero-based ``slot``). That
    mirrors the project-submenu order without leaving the text editor.
    Pressing the slot that is already tagged clears it, matching the
    browse-list toggle behavior. The tag lives only in memory until the note
    is saved, so no store mutation happens here.

    Parameters: self - notes controller; slot - zero-based shortcut slot.
    Returns: key routing decision.
    """
    review_module().notes_assign_compose_project_by_slot(self, slot)
    return False, None, None


def _impl_NotesProjectsMixin__default_workspace_project(self):
    """Return the project a brand-new note starts tagged with, if any.

    While a workspace-filter view is on, a fresh capture is pre-tagged with
    the *first* project assigned to that workspace in store order, so notes
    written on a workspace land in that workspace's project without any
    extra keypress. Ctrl+Alt+←/→ (or the usual Ctrl+digit slot) still
    overrides it before the note is saved.

    Parameters: self - notes controller.
    Returns: first workspace project ID or None.
    """
    return review_module().notes_default_workspace_project(self)


def _impl_NotesProjectsMixin__cycle_compose_project(self, direction: int):
    """Step the compose draft's project tag (Ctrl+Alt+←/→ while composing).

    In-memory only, exactly like :meth:`_assign_compose_project_by_slot`;
    the tag reaches the store when the note is saved.

    Parameters: self - notes controller; direction - signed cycle step.
    Returns: key routing decision.
    """
    review_module().notes_cycle_compose_project(self, direction)
    return False, None, None


def _impl_NotesProjectsMixin__cycle_selected_project(self, direction: int, sweep_code: int):
    """Step the highlighted note's project tag on the browse list.

    The browse-list sibling of :meth:`_cycle_compose_project`. Unlike the
    Ctrl+digit slot this never clears a tag, so it cannot eject a note from
    a project filter that excludes "none"; it also does not arm
    hold-to-sweep, since a held cycle would walk the project list rather
    than replicate one tag. Multi-selection is honored: every marked note
    is retagged to the same next project, computed from the note under the
    cursor so a mixed selection converges instead of scattering.

    Parameters: self - notes controller; direction - signed cycle step; sweep_code - held key code.
    Returns: key routing decision.
    """
    review_module().notes_cycle_selected_project(self, direction, sweep_code)
    return False, None, None
