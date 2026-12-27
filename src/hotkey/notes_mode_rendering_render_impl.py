"""Connect the notes controller to the native screen renderers."""
import sys
import threading

from ..lazy_facade import facade_loader
from ..native import review_module

_facade = facade_loader(__package__, "notes_mode_rendering")


def _impl_NotesRenderingMixin__render_commit_log(self):
    """Return the commit-log submenu body for the selected project.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_commit_log(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_unpushed_push_menu(self):
    """Render a bounded branch picker with the selected commit preview.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_unpushed_push_menu(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_worktree_diff(self):
    """Return the Alt+W breakdown body: one row per known checkout.

    Rows are grouped under a project header line and carry the checkout's
    directory label, its branch, and the same green/red ``+A/-R`` marker
    the projects menu uses, so the numbers add up visibly to the project
    total shown there. Clean checkouts render a ``clean`` word instead of a
    ``+0/-0`` marker, and placeholder rows explain projects that have
    nothing to show yet.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_worktree_diff(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_note_worktree(self):
    """Return the worktree picker for the selected note.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_note_worktree(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_transfer(self):
    """Render the transfer overlay and its configured compact shortcut.

    Parameters: self - controller with the active transfer state.
    Returns: the transfer overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_transfer(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_model_catalog(self):
    """Render Ctrl+Shift+M's provider and model enablement menu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_model_catalog(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_agent_presets(self, *, picking: bool=False):
    """Render the branded preset picker or its management menu.

    Parameters: self - notes controller; picking - whether selecting a preset.
    Returns: marker-encoded menu text.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> picking={picking}", file=sys.stderr)
    result = review_module().render_agent_presets(self, _facade(), picking)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_agent_menu(self):
    """Return the current stage of the send-to-agent menu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_agent_menu(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result
