"""Connect the notes controller to the native screen renderers."""
import sys
import threading

from ..lazy_facade import facade_loader
from ..native import review_module

_facade = facade_loader(__package__, "notes_mode_rendering")


def _impl_NotesRenderingMixin__render_project_export(self):
    """Return the project features-export progress/result UI.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_project_export(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_prompt(self):
    """Return the selected-project generation progress/result UI.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_project_prompt(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_goal_refinement(self):
    """Render progress, all questions, and text-only Goal review.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_goal_refinement(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_task_split(self):
    """Render the F12 generation state and proposed child-task texts.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_task_split(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_backlog_review(self):
    """Show one todo and its project before any generation is requested.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_backlog_review(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_task_split_prompt(self):
    """Render the centered free-text instructions used to revise a split.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_task_split_prompt(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_menu(self):
    """Return the project selector submenu shown beside the note text.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_project_menu(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_github_activity(self):
    """Render recent star and fork additions with their event timestamps.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_github_activity(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_config(self):
    """Return the project config submenu with name, RGB fields, and preview.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_project_config(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_rename(self):
    """Return the focused repository-name editor for the selected project.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_project_rename(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_brain_dump(self):
    """Return the dedicated brain-dump view: a live numbered list of notes.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_brain_dump(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_compose(self):
    """Return color-marked priority, inline time, note text, and hotkey legend.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_compose(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result
