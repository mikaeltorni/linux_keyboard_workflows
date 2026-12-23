"""Release, hold, and autorepeat policy applied before any notes shortcut.

Each handler either returns the routing decision for the key event or
``UNHANDLED``, which lets the next handler in ``NOTES_EVENT_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def _rearm_early_repeat(self, event):
    """Restart the browse-move hold when a repeat outlives an early release.

    Parameters: self - controller; event - evdev event.
    Returns: None.
    """
    # value-2 on a collection-move key re-arms the hold after one interface
    # released early; the event is still swallowed by the policy below.
    if event.value == 2 and (
        event.code in self._browse_move_fired
        or event.code in self._browse_move_press_depth
        or _facade().time.monotonic() < self._browse_move_cool_until.get(event.code, 0.0)
    ):
        self._note_browse_move_repeat(event.code)


def settle_key_release(self, key):
    """Finish a released key and swallow a cascaded Enter.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # Releases never edit state, but the release of a key forwarded to the OS
    # before notes mode opened must still be forwarded so it is not stuck.
    if key.event.value == 0:
        if key.event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            self._goal_accept_enter_held = False
        if (
            key.event.code in self._browse_move_fired
            or key.event.code in self._browse_move_press_depth
            or key.event.code in self._browse_move_cool_until
        ):
            self._note_browse_move_release(key.event.code)
        # Releasing the held sweep key ends the hold-to-sweep run.
        if key.event.code == self._sweep_code:
            self._clear_sweep()
        if (
            key.forwarded_down is not None
            and key.event.code in key.forwarded_down
            and key.forward is not None
        ):
            return key.forward(key.event)
        return False, None, None
    if (
        self._goal_accept_enter_held
        and key.event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
    ):
        if key.event.value == 1:
            self.logger.info(
                "notes_mode.py:goal_refinement_enter_cascade_suppressed"
            )
        return False, None, None
    return UNHANDLED


def limit_held_key(self, key):
    """Stop a held key from repeating a data-changing action.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # Collection-moving browse keys are destructive: promote, mark done,
    # block, demote, archive. Normal autorepeat is rejected below, but a
    # duplicate value-1 (same device, second grabbed interface, or a
    # synthetic press/release "repeat") would otherwise act on the next row.
    # Unmatched press depth + value-2 re-arm keep one physical hold single-
    # fire across multi-device desync; cooldown covers synthetic cycles.
    # Plain Up/Down stay out of this policy so navigation holds still work.
    if key.event.value == 1 and self._is_browse_collection_move_key(
        key.event.code,
        shift_down=key.shift_down,
        ctrl_down=key.ctrl_down,
        alt_down=key.alt_down,
    ):
        if self._note_browse_move_press(key.event.code):
            if key.event.code not in self._browse_move_suppression_logged:
                self.logger.info(
                    "notes_mode.py:browse_move_hold_suppressed",
                    code=key.event.code,
                    list_kind=self.list_kind,
                )
                self._browse_move_suppression_logged.add(key.event.code)
            return False, None, None
    # Autorepeat policy: navigation-only keys repeat; data-changing shortcuts
    # are single-fire. The armed hold-to-sweep key is blocked here so its
    # autorepeat cannot re-toggle the note it already edited; plain ↑/↓
    # autorepeat with an armed sweep still applies the sweep downstream.
    if key.event.value == 2 and key.event.code == self._sweep_code:
        return False, None, None
    _rearm_early_repeat(self, key.event)
    if key.event.value == 2 and not self._autorepeat_allowed(
        key.event.code,
        shift_down=key.shift_down,
        ctrl_down=key.ctrl_down,
        alt_down=key.alt_down,
        meta_down=key.meta_down,
        caps_lock=key.caps_lock,
    ):
        return False, None, None
    return UNHANDLED
