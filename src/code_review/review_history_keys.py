"""Review keys that show published history and choose the delivery.

Each handler either returns the decision for the key press or ``UNHANDLED``,
which lets the next handler in ``review_keys`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from ..key_routing import UNHANDLED
from .review_navigation_keys import is_worktree_skip

_facade = facade_loader(__package__, "controller")
# hotkey.__init__ imports the review controller; resolve the keymap lazily.
_keymap = facade_loader(f"{__package__.rpartition('.')[0]}.hotkey", "notes_keymap")


def toggle_published_history(self, key):
    """Show or leave the published history.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    workspace = self.workspace
    history_key = key.code == _keymap().REVIEW_PUBLISHED_KEYCODE and not (key.ctrl_down or key.alt_down or key.shift_down)
    if workspace and (
        (key.preview and (history_key or key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE)))
        or (
            history_key and workspace.published_files and not workspace.files
            and not (self.loading or self.accepting)
        )
    ):
        self.workspace = _facade().replace(
            workspace,
            files=() if key.preview else workspace.published_files,
            viewing_published=not key.preview,
        )
        self._warm_visual_cache()
        self.file_index = self.line_index = 0
        self._present()
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def keep_history_read_only(self, key):
    """Swallow every key except navigation in published history.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    print(f"self={object.__repr__(self)} key={key._replace(ordered_candidate=None)}")
    if key.preview and not (
        is_worktree_skip(key)
        or (key.code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN) and not key.alt_down)
        or key.code in (_facade().ecodes.KEY_PAGEUP, _facade().ecodes.KEY_PAGEDOWN)
        or (key.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT) and key.alt_down)
    ):
        print(False, None, None)
        return False, None, None
    print(UNHANDLED)
    return UNHANDLED


def choose_delivery(self, key):
    """Let an open delivery choice take the key.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self._handle_delivery_choice(key.code, key.ctrl_down, key.alt_down, key.shift_down):
        print(False, None, None)
        return False, None, None
    return UNHANDLED
