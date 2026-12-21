"""Track held modifier keys and keys forwarded to the OS during capture.

This module provides ModifierTracker, which isolates the modifier bookkeeping
the event-routing pipeline depends on:

    - Whether Ctrl or Alt is currently held (used by capture shortcuts and the
      inline notes metadata editor).
    - Which Shift keys are held (used to resolve shifted characters while
      typing into the command overlay).
    - Which keycodes have been forwarded to the OS and not yet released, so a
      modifier held across a section-trigger press never gets stuck down when
      its release arrives mid-capture.

Modules:
    - ModifierTracker: Mutable held-key and forwarded-key state.
"""

from evdev import InputEvent, ecodes

from ..base_component import BaseComponent

_CTRL_KEYCODES = (ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL)
_ALT_KEYCODES = (ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT)
_SHIFT_KEYCODES = (ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT)
# The Super/Meta ("Windows") keys. Tracked so the notes inline editor can use
# Ctrl+Super+digit for agent-preset (model) slots, which stays typing-safe: unlike
# Shift+digit it never has to double as a symbol (! @ # …) in the text editor.
_META_KEYCODES = (ecodes.KEY_LEFTMETA, ecodes.KEY_RIGHTMETA)


class ModifierTracker(BaseComponent):
    """Tracks held Ctrl/Alt/Shift keys and keycodes forwarded to the OS.

    The tracker is intentionally state-only: it observes events and answers
    queries, but never makes routing decisions. EventRouter owns the policy and
    delegates the bookkeeping here.

    Attributes:
        ctrl_pressed: True while a Ctrl key is held down.
        ctrl_down: The individual Ctrl keycodes currently held.
        left_ctrl_pressed: True while Left Ctrl is held.
        alt_pressed: True while an Alt key is held down.
        alt_down: The individual Alt keycodes currently held.
        meta_pressed: True while a Super/Meta key is held down.
        meta_down: The individual Super/Meta keycodes currently held.
        shift_down: Currently held Shift key codes.
        caps_lock: True while Caps Lock is toggled on, so letters typed into the
            command overlay come out uppercase without holding Shift. Tracked by
            toggling on each Caps Lock press observed during a session.
        forwarded_down: Keycodes whose press was forwarded to the OS and not yet
            released; their releases must always be forwarded so held modifiers
            never get stuck down across a section-trigger press.
    """

    def __init__(self, logger=None) -> None:
        """Initialize an empty tracker with no held or forwarded keys.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        self.ctrl_pressed: bool = False
        self.ctrl_down: set[int] = set()
        self.left_ctrl_pressed: bool = False
        self.alt_pressed: bool = False
        self.alt_down: set[int] = set()
        self.meta_pressed: bool = False
        self.meta_down: set[int] = set()
        self.shift_down: set[int] = set()
        self.caps_lock: bool = False
        self.forwarded_down: set[int] = set()
        super().__init__(logger)
        self.log_entry("modifier_tracker.py_ModifierTracker.__init__")

    def observe(self, event: InputEvent) -> None:
        """Update Ctrl/Alt/Shift held-state from an incoming key event.

        Args:
            event: evdev input event whose code/value updates modifier state.
                Press (value 1) and release (value 0) toggle held-state;
                autorepeat (value 2) is ignored so held keys stay held.
        """
        self.log_verbose("modifier_tracker.py_observe", event=event)
        if event.code in _CTRL_KEYCODES:
            if event.value == 1:
                self.ctrl_down.add(event.code)
                self.ctrl_pressed = True
                if event.code == ecodes.KEY_LEFTCTRL:
                    self.left_ctrl_pressed = True
            elif event.value == 0:
                self.ctrl_down.discard(event.code)
                self.ctrl_pressed = bool(self.ctrl_down)
                if event.code == ecodes.KEY_LEFTCTRL:
                    self.left_ctrl_pressed = ecodes.KEY_LEFTCTRL in self.ctrl_down
        elif event.code in _ALT_KEYCODES:
            if event.value == 1:
                self.alt_down.add(event.code)
                self.alt_pressed = True
            elif event.value == 0:
                self.alt_down.discard(event.code)
                self.alt_pressed = bool(self.alt_down)
        elif event.code in _META_KEYCODES:
            if event.value == 1:
                self.meta_down.add(event.code)
                self.meta_pressed = True
            elif event.value == 0:
                self.meta_down.discard(event.code)
                self.meta_pressed = bool(self.meta_down)
        elif event.code in _SHIFT_KEYCODES:
            if event.value == 1:
                self.shift_down.add(event.code)
            elif event.value == 0:
                self.shift_down.discard(event.code)
        elif event.code == ecodes.KEY_CAPSLOCK and event.value == 1:
            # Caps Lock is a latch: each fresh press flips the state. Autorepeat
            # (value 2) and release (value 0) leave it unchanged.
            self.caps_lock = not self.caps_lock

    def note_forwarded(self, event: InputEvent) -> None:
        """Record that a key event was forwarded to the OS.

        A forwarded press is remembered as held; its matching release clears the
        record. Autorepeat events leave the set unchanged.

        Args:
            event: The event being forwarded to the OS.
        """
        self.log_verbose("modifier_tracker.py_note_forwarded", event=event)
        if event.value == 1:
            self.forwarded_down.add(event.code)
        elif event.value == 0:
            self.forwarded_down.discard(event.code)

    def is_forwarded_down(self, keycode: int) -> bool:
        """Return True when the keycode's forwarded press has not been released.

        Args:
            keycode: evdev key code to query.

        Returns:
            ``True`` when the keycode's forwarded press has not yet been released.
        """
        return keycode in self.forwarded_down

    def reset_after_input_loss(self) -> None:
        """Clear held-key state that cannot survive an evdev device replacement.

        Caps Lock is intentionally preserved because it is a desktop latch, not
        a physically held key. The interceptor registers a fresh LED-state
        reader for the replacement devices before emitting text.
        """
        self.log_entry(
            "modifier_tracker.py_reset_after_input_loss",
            forwarded_count=len(self.forwarded_down),
        )
        self.ctrl_pressed = False
        self.ctrl_down.clear()
        self.left_ctrl_pressed = False
        self.alt_pressed = False
        self.alt_down.clear()
        self.meta_pressed = False
        self.meta_down.clear()
        self.shift_down.clear()
        self.forwarded_down.clear()

    @property
    def right_ctrl_pressed(self) -> bool:
        """Return whether the Right Ctrl key is held.

        Parameters: self - modifier state tracker.
        Returns: whether Right Ctrl is among the held keys.
        """
        return ecodes.KEY_RIGHTCTRL in self.ctrl_down

    @property
    def left_alt_pressed(self) -> bool:
        """Return whether Left Alt is held for the workspace assignment chord."""
        return ecodes.KEY_LEFTALT in self.alt_down
