"""Connect the notes controller to the native screen renderers."""
import sys
import threading

from ..lazy_facade import facade_loader
from ..native import review_module

_facade = facade_loader(__package__, "notes_mode_rendering")


def _impl_NotesRenderingMixin__render_note_row(self, index: int, *, is_history: bool):
    """Return one formatted browse row for a unified list index.
    Parameters: self - notes controller; index - unified position; is_history - history row.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> index={index} is_history={is_history}", file=sys.stderr)
    result = review_module().render_note_row(self, _facade(), index, is_history)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_active_view(self):
    """Return active blocks, listing chained tasks in the Blocked table.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_active_view(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_search_box(self):
    """Return the temporary Ctrl+F search input row shown at the list bottom.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_search_box(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_view(self):
    """Return the multi-line list overlay text for the current selection.
    Parameters: self - notes controller.
    Returns: formatted screen text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_view(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_completion_footer(self):
    """Return the bottom-of-screen project completion footer, wrapped to width.
    Parameters: self - notes controller.
    Returns: footer rows.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_completion_footer(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result
