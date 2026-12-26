"""Cursor and revealed rows of the notes list, moved by native code.

The rules live in ``rust/src/hotkey/screen.rs``. Python owns the memory, so
reading or setting the cursor is a plain field access; only a key press that
moves it makes a call.

Components:
    - Screen: one browse list and its movement operations.
"""

from __future__ import annotations

import ctypes
from functools import lru_cache

from ..native import LIBRARY
from .notes_mode_constants import PAGE_SIZE

_NUMBER = ctypes.c_int64


class Screen(ctypes.Structure):
    """One browse list. The fields match the Rust ``Screen`` in order."""

    _fields_ = [
        ("cursor", _NUMBER),
        ("revealed", _NUMBER),
        ("anchor", _NUMBER),
        ("total", _NUMBER),
        ("page", _NUMBER),
        ("paginated", _NUMBER),
        ("in_progress", _NUMBER),
        ("scheduled", _NUMBER),
        ("todo", _NUMBER),
        ("blocked", _NUMBER),
        ("order", ctypes.POINTER(_NUMBER)),
        ("order_length", ctypes.c_size_t),
    ]

    def __init__(self) -> None:
        """Create an empty list.

        Parameters: self - the screen.
        Returns: None.
        """
        super().__init__(anchor=-1, page=PAGE_SIZE)

    def set_order(self, rows: list[int] | None) -> None:
        """Choose the order in which the arrow keys visit rows.

        Parameters: self - the screen; rows - the order, or None for top to bottom.
        Returns: None.
        """
        self.order = None if rows is None else (_NUMBER * len(rows))(*rows)
        self.order_length = len(rows or ())

    def locate(self, row: int) -> tuple[int, int]:
        """Find the section holding a row.

        Parameters: self - the screen; row - the row.
        Returns: the section number and the row's position inside it.
        """
        offset = _NUMBER()
        section = _library().kbw_screen_locate(self, row, offset)
        return section, offset.value

    def step(self, steps: int, *, wrap: bool) -> bool:
        """Move the cursor by rows.

        Parameters: self - the screen; steps - rows, negative for up; wrap - whether to wrap.
        Returns: True when the cursor took a step.
        """
        return _library().kbw_screen_step(self, steps, wrap)

    def section_edge(self, *, up: bool) -> None:
        """Jump to the edge of the cursor's section, then of the next one.

        Parameters: self - the screen; up - whether to move up.
        Returns: None.
        """
        _library().kbw_screen_section_edge(self, up)

    def select(self, *, up: bool) -> list[int]:
        """Grow or shrink the Shift selection by one row.

        Parameters: self - the screen; up - whether to move up.
        Returns: the selected rows, empty when nothing can be selected.
        """
        rows = (_NUMBER * max(self.total, self.order_length))()
        return rows[: _library().kbw_screen_select(self, up, rows)]

    def keep(self, section: int, offset: int) -> None:
        """Put the cursor back inside a section after the list changed.

        Parameters: self - the screen; section - its number; offset - the row inside it.
        Returns: None.
        """
        _library().kbw_screen_keep(self, section, offset)

    def viewport(self, budget: int) -> tuple[int, int]:
        """Choose the rows that fit on the monitor.

        Parameters: self - the screen; budget - rows that fit.
        Returns: the first row and the row after the last.
        """
        end = _NUMBER()
        return _library().kbw_screen_viewport(self, budget, end), end.value


@lru_cache(maxsize=1)
def _library() -> ctypes.PyDLL:
    """Load the native screen functions once.

    Parameters: None.
    Returns: the library with its functions declared.
    """
    library = ctypes.PyDLL(str(LIBRARY))
    screen, number = ctypes.POINTER(Screen), ctypes.POINTER(_NUMBER)
    for name, result, arguments in (
        ("size", ctypes.c_size_t, ()),
        ("locate", ctypes.c_size_t, (screen, _NUMBER, number)),
        ("step", ctypes.c_bool, (screen, _NUMBER, ctypes.c_bool)),
        ("section_edge", None, (screen, ctypes.c_bool)),
        ("select", ctypes.c_size_t, (screen, ctypes.c_bool, number)),
        ("keep", None, (screen, ctypes.c_size_t, _NUMBER)),
        ("viewport", _NUMBER, (screen, _NUMBER, number)),
    ):
        function = getattr(library, f"kbw_screen_{name}")
        function.restype = result
        function.argtypes = arguments
    if library.kbw_screen_size() != ctypes.sizeof(Screen):
        raise RuntimeError("Rebuild the native library: its screen layout differs.")
    return library
