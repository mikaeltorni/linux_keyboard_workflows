"""Held and forwarded keys, kept by native code.

The rules live in ``rust/src/hotkey/router.rs``. Python owns the memory, so
reading a modifier is a plain field access; only a key event makes a call.

Components:
    - KeyState: the memory shared with Rust.
    - ForwardedKeys: the keys that the desktop still holds, as a set.
    - ModifierTracker: held modifiers and the native routing calls.
"""

from __future__ import annotations

import ctypes
from collections.abc import MutableSet
from functools import lru_cache

from evdev import InputEvent, ecodes

from ..base_component import BaseComponent
from ..native import LIBRARY


def _pair(left: int, right: int) -> tuple[frozenset[int], ...]:
    """List the held keys for each value of a modifier field.

    Parameters: left - the key of bit 0; right - the key of bit 1.
    Returns: four sets, indexed by the field's value.
    """
    return frozenset(), frozenset({left}), frozenset({right}), frozenset({left, right})


_CTRL = _pair(ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL)
_ALT = _pair(ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT)
_META = _pair(ecodes.KEY_LEFTMETA, ecodes.KEY_RIGHTMETA)
_SHIFT = _pair(ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT)


class KeyState(ctypes.Structure):
    """Key state. The fields match the Rust ``KeyState`` in order."""

    _fields_ = [
        ("forwarded", ctypes.c_uint64 * 12),
        ("ctrl", ctypes.c_uint8),
        ("alt", ctypes.c_uint8),
        ("meta", ctypes.c_uint8),
        ("shift", ctypes.c_uint8),
        ("caps_lock", ctypes.c_uint8),
    ]


class ForwardedKeys(MutableSet):
    """The keys whose press reached the desktop and whose release did not."""

    def __init__(self, state: KeyState) -> None:
        """Read and change the keys of one state.

        Parameters: self - the set; state - the shared memory.
        Returns: None.
        """
        self._state = state

    @classmethod
    def _from_iterable(cls, keys) -> set[int]:
        """Build the result of a set operation as an ordinary set.

        Parameters: cls - this class; keys - the resulting keys.
        Returns: the keys.
        """
        return set(keys)

    def __contains__(self, key: object) -> bool:
        """Report whether the desktop holds a key.

        Parameters: self - the set; key - the key code.
        Returns: whether it is held.
        """
        return 0 <= key < 768 and bool(self._state.forwarded[key >> 6] >> (key & 63) & 1)

    def __iter__(self):
        """List the held keys.

        Parameters: self - the set.
        Returns: an iterator over key codes.
        """
        return (key for key in range(768) if key in self)

    def __len__(self) -> int:
        """Count the held keys.

        Parameters: self - the set.
        Returns: the count.
        """
        return sum(word.bit_count() for word in self._state.forwarded)

    def add(self, key: int) -> None:
        """Record a forwarded press.

        Parameters: self - the set; key - the key code.
        Returns: None.
        """
        _library().kbw_keys_forwarded(self._state, key, 1)

    def discard(self, key: int) -> None:
        """Record a forwarded release.

        Parameters: self - the set; key - the key code.
        Returns: None.
        """
        _library().kbw_keys_forwarded(self._state, key, 0)


class ModifierTracker(BaseComponent):
    """Held modifiers and the native calls that route a key.

    Every method runs on the grabbed input thread, so none of them prints.
    """

    def __init__(self, logger=None) -> None:
        """Start with no key held.

        Parameters: self - the tracker; logger - optional debug logger.
        Returns: None.
        """
        self.state = KeyState()
        self.forwarded_down = ForwardedKeys(self.state)
        self._native = _library()
        super().__init__(logger)
        self.log_entry("modifier_tracker.py_ModifierTracker.__init__")

    def observe(self, event: InputEvent) -> None:
        """Record a modifier press or release. Repeats change nothing.

        Parameters: self - the tracker; event - the key event.
        Returns: None.
        """
        self._native.kbw_keys_observe(self.state, event.code, event.value)

    def note_forwarded(self, event: InputEvent) -> None:
        """Record that a press or release reached the desktop.

        Parameters: self - the tracker; event - the forwarded key event.
        Returns: None.
        """
        self._native.kbw_keys_forwarded(self.state, event.code, event.value)

    def begin(self, event: InputEvent, modes: int) -> int:
        """Record an event and settle it when the desktop owns it.

        Parameters: self - the tracker; event - the key event; modes - open modes.
        Returns: the number of the next step.
        """
        return self._native.kbw_keys_begin(self.state, event.type, event.code, event.value, modes)

    def route(self, event: InputEvent, modes: int, stage: int) -> int:
        """Choose who handles a key that the desktop does not own.

        Parameters: self - the tracker; event - the key event; modes - open modes;
        stage - where to resume, 0 for a new key.
        Returns: the number of the next step.
        """
        return self._native.kbw_keys_route(self.state, event.code, event.value, modes, stage)

    def is_forwarded_down(self, keycode: int) -> bool:
        """Report whether the desktop still holds a key.

        Parameters: self - the tracker; keycode - the key.
        Returns: whether it is held.
        """
        return keycode in self.forwarded_down

    def reset_after_input_loss(self) -> None:
        """Release every key after a keyboard was replaced.

        Caps Lock is a latch in the desktop, so it keeps its state.

        Parameters: self - the tracker.
        Returns: None.
        """
        self.log_entry(
            "modifier_tracker.py_reset_after_input_loss",
            forwarded_count=len(self.forwarded_down),
        )
        caps_lock = self.state.caps_lock
        ctypes.memset(ctypes.byref(self.state), 0, ctypes.sizeof(self.state))
        self.state.caps_lock = caps_lock

    @property
    def ctrl_down(self) -> frozenset[int]:
        """List the held Ctrl keys.

        Parameters: self - the tracker.
        Returns: their key codes.
        """
        return _CTRL[self.state.ctrl]

    @property
    def ctrl_pressed(self) -> bool:
        """Report whether a Ctrl key is held.

        Parameters: self - the tracker.
        Returns: whether one is held.
        """
        return self.state.ctrl != 0

    @property
    def alt_down(self) -> frozenset[int]:
        """List the held Alt keys.

        Parameters: self - the tracker.
        Returns: their key codes.
        """
        return _ALT[self.state.alt]

    @property
    def alt_pressed(self) -> bool:
        """Report whether a Alt key is held.

        Parameters: self - the tracker.
        Returns: whether one is held.
        """
        return self.state.alt != 0

    @property
    def meta_down(self) -> frozenset[int]:
        """List the held Super keys.

        Parameters: self - the tracker.
        Returns: their key codes.
        """
        return _META[self.state.meta]

    @property
    def meta_pressed(self) -> bool:
        """Report whether a Super key is held.

        Parameters: self - the tracker.
        Returns: whether one is held.
        """
        return self.state.meta != 0

    @property
    def shift_down(self) -> frozenset[int]:
        """List the held Shift keys.

        Parameters: self - the tracker.
        Returns: their key codes.
        """
        return _SHIFT[self.state.shift]

    @property
    def left_ctrl_pressed(self) -> bool:
        """Report whether Left Ctrl is held.

        Parameters: self - the tracker.
        Returns: whether Left Ctrl is held.
        """
        return self.state.ctrl & 1 != 0

    @property
    def right_ctrl_pressed(self) -> bool:
        """Report whether Right Ctrl is held.

        Parameters: self - the tracker.
        Returns: whether Right Ctrl is held.
        """
        return self.state.ctrl & 2 != 0

    @property
    def left_alt_pressed(self) -> bool:
        """Report whether Left Alt is held.

        Parameters: self - the tracker.
        Returns: whether Left Alt is held.
        """
        return self.state.alt & 1 != 0

    @property
    def caps_lock(self) -> bool:
        """Report whether Caps Lock is on.

        Parameters: self - the tracker.
        Returns: whether Caps Lock is on.
        """
        return self.state.caps_lock != 0


@lru_cache(maxsize=1)
def _library() -> ctypes.PyDLL:
    """Load the native routing functions once.

    Parameters: None.
    Returns: the library with its functions declared; raises RuntimeError when
    the library was built from another layout.
    """
    library = ctypes.PyDLL(str(LIBRARY))
    state = ctypes.POINTER(KeyState)
    code, value, modes = ctypes.c_uint16, ctypes.c_int32, ctypes.c_uint32
    for name, result, arguments in (
        ("size", ctypes.c_size_t, ()),
        ("observe", None, (state, code, value)),
        ("forwarded", None, (state, code, value)),
        ("begin", ctypes.c_uint8, (state, ctypes.c_uint16, code, value, modes)),
        ("route", ctypes.c_uint8, (state, code, value, modes, ctypes.c_uint8)),
    ):
        function = getattr(library, f"kbw_keys_{name}")
        function.restype, function.argtypes = result, arguments
    if library.kbw_keys_size() != ctypes.sizeof(KeyState):
        raise RuntimeError(f"{LIBRARY} does not match src/hotkey/modifier_tracker.py; rebuild it")
    return library
