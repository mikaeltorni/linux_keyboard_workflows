"""Render clone, tag and dispatch screens through the shared display facade."""
from __future__ import annotations

import sys
import threading

from ..notes.notes_store import NoteEntry
from ..native import review_module
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_rendering")


def _impl_NotesRenderingMixin__render_merge_instance_picker(self):
    """Return the conflict-fix LLM instance picker overlay text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    pending = getattr(self, "_merge_instance_picker", None) or {}
    instances = tuple(pending.get("instances") or ())
    cursor = int(pending.get("cursor") or 0)
    conflicts = getattr(self, "_merge_conflict_results", None) or []
    count = len(conflicts)
    result = review_module().render_merge_instance_picker(_facade(), instances, cursor, count)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_dispatch_prompt(self):
    """Return the note-less dispatch-run picker overlay text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_dispatch_prompt(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_group_members(self):
    """Return the project membership picker for the active group.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_group_members(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_tag_markers_for_entry(self, entry: NoteEntry):
    """Return the full trailing tag block for one note entry.
    Parameters: self - notes controller; entry - selected entry.
    Returns: formatted overlay text.
    """
    return review_module().render_tag_markers_for_entry(self, entry)


def _impl_NotesRenderingMixin__render_tag_menu(self):
    """Return the tag selector submenu shown beside the note text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_tag_menu(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_tag_config(self):
    """Return the tag config submenu with name, RGB fields, and preview.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_tag_config(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_repo(self):
    """Return the repository picker shown for the project being tagged.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_project_repo(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_clone_menu(self):
    """Return the GitHub clone browser overlay body (full-monitor list).
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    with self._clone_lock:
        progress = self._clone_progress
    result = review_module().render_clone_menu(self, _facade(), progress)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_clone_owner(self):
    """Return the owner line-editor overlay.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_clone_owner(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_clone_progress(self):
    """Return the dedicated multi-repo git progress window body.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    with self._clone_lock:
        state = (
            self._clone_run_index, self._clone_run_total, self._clone_run_repo_name,
            self._clone_run_stage, self._clone_run_detail, self._clone_run_stage_percent,
            self._clone_run_overall_percent, self._clone_run_ok,
            len(self._clone_run_failed), self._clone_job_pending,
        )
    result = review_module().render_clone_progress(_facade(), state)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_clone_setup(self):
    """Return the post-clone project name + identifier form.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_clone_setup(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_clone_favourites(self):
    """Return the favourite-owners submenu body.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_clone_favourites(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result
