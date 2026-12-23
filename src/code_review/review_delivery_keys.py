"""Review keys that push, complete, or close a review.

Each handler either returns the decision for the key press or ``UNHANDLED``,
which lets the next handler in ``review_keys`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from ..key_routing import UNHANDLED

_facade = facade_loader(__package__, "controller")
# hotkey.__init__ imports the review controller; resolve the keymap lazily.
_keymap = facade_loader(f"{__package__.rpartition('.')[0]}.hotkey", "notes_keymap")


def confirm_push_review(self, key):
    """Approve, block, or close a push review.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self._push_review and not self._edits:
        if key.code == _keymap().REVIEW_SUBJECT_KEYCODE and not (key.alt_down or key.ctrl_down or key.shift_down):
            self._next_subject()
            print(False, None, None)
            return False, None, None
        if key.alt_down and key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            print(False, None, None)
            return False, None, None
        if key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            result = self.close()
            print(result)
            return result
        enter = key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        if isinstance(key.ordered_candidate, _facade().LocalRange) and (enter or key.code == _keymap().REVIEW_PUSH_KEYCODE):
            print(False, None, None)
            return False, None, None
        ordered = bool(key.ordered_candidate and not isinstance(key.ordered_candidate, _facade().LocalRange)
                       and key.ordered_candidate.delivery_repo)
        if enter and ordered and (key.ctrl_down or key.alt_down or key.shift_down):
            print(False, None, None)
            return False, None, None
        if (enter and not key.alt_down) or (
            ordered and key.code == _keymap().REVIEW_PUSH_KEYCODE and not (key.ctrl_down or key.alt_down or key.shift_down)
        ):
            if self._push_review_ready():
                self._check_push_approval(push=True)
            else:
                self._block_unpushed_push()
            print(False, None, None)
            return False, None, None
    return UNHANDLED


def dismiss_vibe_result(self, key):
    """Pass the key on after a vibe result was shown.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self._vibe_result_visible:
        print(True, None, None)
        return True, None, None
    return UNHANDLED


def start_push(self, key):
    """Push the ordered candidate, or start a side push.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if not self._push_review and key.code == _keymap().REVIEW_PUSH_KEYCODE and not (key.ctrl_down or key.alt_down or key.shift_down):
        if key.ordered_candidate is not None:
            if not self.loading and not self.accepting:
                self._push_from_close_confirmation(key.ordered_candidate)
            print(False, None, None)
            return False, None, None
        if not self.loading and not self.accepting:
            result = self._start_side_push()
            print(result)
            return result
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def skip_required_review(self, key):
    """Skip a required review before it is finished.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if (
        key.ctrl_down and not key.alt_down and not key.shift_down
        and key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._required_close and self.sessions
        and self.pending_completion is None and not self.accepting
    ):
        self._skip_review()
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def close_while_loading(self, key):
    """Allow only closing while the review loads.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self.loading:
        if key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            result = self.close()
            print(result)
            return result
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def answer_vibe_confirmation(self, key):
    """Answer the vibe-complete confirmation.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    # Green F4 confirmation owns only its confirm/cancel keys; the
    # completed result returns earlier so it cannot capture input.
    if self._vibe_confirm_ui:
        if self.pending_vibe_complete is not None:
            result = self._handle_vibe_complete_confirm_key(key.code)
            print(result)
            return result
        if key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            result = self.close()
            print(result)
            return result
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def answer_pending_completion(self, key):
    """Finish, push, or cancel the pending completion.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self.pending_completion is not None:
        code = key.code
        plain = not (key.ctrl_down or key.alt_down or key.shift_down)
        if key.ordered_candidate is not None and key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            if plain:
                self._push_from_close_confirmation(key.ordered_candidate, close_after=True)
            print(False, None, None)
            return False, None, None
        if key.ordered_candidate is not None and plain and key.code == _keymap().REVIEW_CLOSE_KEYCODE:
            code = _facade().ecodes.KEY_ENTER
        result = self._handle_pending_completion_key(code)
        print(result)
        return result
    return UNHANDLED


def close_review(self, key):
    """Close the review.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        result = self.close()
        print(result)
        return result
    return UNHANDLED


def swallow_while_busy(self, key):
    """Swallow every key while accepting or loading.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self.accepting or self.loading:
        print(False, None, None)
        return False, None, None
    return UNHANDLED
