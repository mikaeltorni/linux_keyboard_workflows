"""Review keys for open prompts, which own the keyboard first.

Each handler either returns the decision for the key press or ``UNHANDLED``,
which lets the next handler in ``review_keys`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from ..key_routing import UNHANDLED

_facade = facade_loader(__package__, "controller")


def swallow_when_inactive(self, key):
    """Swallow every key while no review is open.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if not self.active:
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def answer_skip_prompt(self, key):
    """Answer an open skip prompt.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    from .controller_skip import current_prompt, handle_skip_key
    from .controller_skip_queue import QueueSkipPrompt, handle_queue_skip_key

    prompt = current_prompt(self)
    if prompt:
        handler = handle_queue_skip_key if isinstance(prompt, QueueSkipPrompt) else handle_skip_key
        result = handler(self, prompt, key.code, not (key.ctrl_down or key.alt_down or key.shift_down))
        print(result)
        return result
    return UNHANDLED


def close_while_preparing(self, key):
    """Allow only closing while the review is prepared.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self.preparing_open:
        if key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            self.close()
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def answer_decline_prompt(self, key):
    """Confirm or cancel reverting the selected file.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self._decline_generation == self._generation:
        if key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE):
            self._decline_generation = None
            self._present()
        elif key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER) and not (key.alt_down or key.ctrl_down or key.shift_down):
            self._decline_generation = None
            self.confirm_accept = False
            self.accepting = True
            self.message = "Committing file revert…"
            self._present()
            self._submit(_facade().partial(self._commit_decline, self._generation, self.workspace,
                                 self._baseline, self._file()), name="review-decline")
        print(False, None, None)
        return False, None, None
    return UNHANDLED


def approve_edits(self, key):
    """Approve pending edits, or let navigation keys through.

    Parameters: self - review controller; key - review key press.
    Returns: the key decision, or UNHANDLED.
    """
    if self._edits:
        enter = key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        if self.accepting or enter or key.code not in (
            _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE, _facade().ecodes.KEY_PAGEUP, _facade().ecodes.KEY_PAGEDOWN,
            _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN,
        ) or (key.alt_down and key.code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN)):
            if enter and self.confirm_accept and not (self.accepting or key.ctrl_down or key.alt_down or key.shift_down):
                self._approve_edits()
            print(False, None, None)
            return False, None, None
    return UNHANDLED
