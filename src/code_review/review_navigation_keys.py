"""Review keys that switch session, worktree, file, and line.

Each handler either returns the decision for the key press or ``UNHANDLED``,
which lets the next handler in ``review_keys`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from ..key_routing import UNHANDLED

_facade = facade_loader(__package__, "controller")
# hotkey.__init__ imports the review controller; resolve the keymap lazily.
_keymap = facade_loader(f"{__package__.rpartition('.')[0]}.hotkey", "notes_keymap")


def skip_completion_review(self, key):
    """Skip a completion review of a linked note.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if (
        key.ctrl_down
        and not key.alt_down
        and not key.shift_down
        and key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._completion_review
        and self.workspace is not None
        and self.sessions
        and self.sessions[self.session_index].note_id
    ):
        self._skip_review()
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def is_worktree_skip(key):
    """Recognize the exact review shortcut in both editable and historical diffs.
    Parameters: key - review key press with resolved modifiers.
    Returns: whether the key requests a worktree skip.
    """
    print(f"key={key._replace(ordered_candidate=None)}")
    result = (key.ctrl_down and not key.alt_down and not key.shift_down
              and key.code == _keymap().REVIEW_SKIP_WORKTREE_KEYCODE)
    print(result)
    return result


def switch_worktree(self, key):
    """Switch to the adjacent worktree.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    print(f"self={object.__repr__(self)} key={key._replace(ordered_candidate=None)}")
    if is_worktree_skip(key):
        if self._multiple_cli_worktrees():
            self._switch_worktree(1)
        # Never let Ctrl+Right fall through to checking or submitting a file.
        print(False, None, None)
        return False, None, None
    if (key.ctrl_down and key.code in _keymap().REVIEW_WORKTREE_DIRECTIONS
            and (key.alt_down or (not key.shift_down and self._multiple_cli_worktrees()))):
        self._switch_worktree(_keymap().REVIEW_WORKTREE_DIRECTIONS[key.code])
        print(False, None, None)
        return False, None, None
    print(UNHANDLED)
    return UNHANDLED


def switch_session(self, key):
    """Switch to the adjacent session.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if key.alt_down and key.code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._switch_session(-1 if key.code == _facade().ecodes.KEY_UP else 1)
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def handle_empty_review(self, key):
    """Handle a key when there is no file to show.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self.workspace is None or not self.workspace.files:
        self._handle_empty_review(key.code, plain=not (key.ctrl_down or key.alt_down or key.shift_down))
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def decline_file(self, key):
    """Ask to revert the selected file.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if key.code == _keymap().REVIEW_DECLINE_KEYCODE and not (key.alt_down or key.ctrl_down or key.shift_down):
        self.request_decline()
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def jump_to_agent(self, key):
    """Focus the agent that owns the review.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if key.code == _keymap().REVIEW_AGENT_KEYCODE and not (key.alt_down or key.ctrl_down or key.shift_down):
        self._jump_to_agent()
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def switch_file(self, key):
    """Switch to the adjacent file.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if key.alt_down and key.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        self._switch_file(-1 if key.code == _facade().ecodes.KEY_LEFT else 1)
        if not key.preview:
            self._mark_current_page_visited()
        self._present()
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def move_in_diff(self, key):
    """Move in the diff, accept it, or open the editor.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision.
    """
    last_line = len(self._file().lines) - 1
    if key.ctrl_down and key.shift_down and key.code == _facade().ecodes.KEY_UP:
        self.line_index = 0
    elif key.ctrl_down and key.shift_down and key.code == _facade().ecodes.KEY_DOWN:
        self.line_index = max(last_line, 0)
    elif key.ctrl_down and key.code == _facade().ecodes.KEY_UP:
        self.line_index = max(self.line_index - _facade().FAST_SCROLL_LINES, 0)
    elif key.ctrl_down and key.code == _facade().ecodes.KEY_DOWN:
        self.line_index = min(self.line_index + _facade().FAST_SCROLL_LINES, max(last_line, 0))
    elif key.code == _facade().ecodes.KEY_UP:
        self.line_index = max(self.line_index - 1, 0)
    elif key.code == _facade().ecodes.KEY_DOWN:
        self.line_index = min(self.line_index + 1, len(self._file().lines) - 1)
    elif key.code == _facade().ecodes.KEY_PAGEUP:
        if key.shift_down:
            self._jump_hunk(-1)
        else:
            self._jump_page(-1)
    elif key.code == _facade().ecodes.KEY_PAGEDOWN:
        if key.shift_down:
            self._jump_hunk(1)
        else:
            self._jump_page(1)
    elif key.code == _facade().ecodes.KEY_LEFT:
        if self.confirm_accept:
            self.confirm_accept = False
        else:
            self.file_index = max(self.file_index - 1, 0)
            self.line_index = 0
    elif self.confirm_accept and key.code in (
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
    ):
        # Enter is reserved for finishing after every file/page has
        # been reviewed; Cursor uses its own deliberate chord below.
        self._accept()
        print(False, None, None)
        return False, None, None
    elif key.code == _facade().ecodes.KEY_RIGHT:
        self._advance_or_accept()
        print(False, None, None)
        return False, None, None
    elif (
        key.code == _facade().ecodes.KEY_E
        and key.ctrl_down
        and key.shift_down
        and not key.alt_down
    ):
        self.open_editor()
        print(False, None, None)
        return False, None, None
    if not key.preview:
        self._mark_current_page_visited()
        if self._current_file_pages_complete():
            self._review_notice = ""
    self._present()
    print(False, None, None)
    return False, None, None
