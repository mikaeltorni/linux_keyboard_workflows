"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor.py (SRP split): constants.

The facade interceptor.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

import fcntl
import hashlib
import json
import os
import select
from select import select as media_select
import socket
import struct
import sys
import threading
import time
import traceback
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable
from evdev import InputDevice, InputEvent, UInput, ecodes, list_devices
from .base_component import BaseComponent
from .hotkey.handler import HotkeyHandler
from .hotkey.notes_keymap import BROWSE_ARROW_KEYCODES, REVIEW_RETURN_KEYCODE
from .hotkey.sequence_tracker import HotkeySequenceTracker, SequenceDecision
from .hotkey.settings import HotkeySettings
from .keystroke_emitter import KeystrokeEmitter
from .keyboard.finder import (
    FORWARDING_DEVICE_NAME,
    WHEEL_FORWARDING_DEVICE_NAME,
    KeyboardFinder,
    NoKeyboardDevicesError,
    has_keyboard_keycodes,
    is_own_relay_output,
    is_virtual_uinput_device,
)
from .keyboard.pointer_finder import PointerFinder
from .keyboard_passthrough import keyboard_passthrough_enabled
from .keyboard.translator import KeyTranslator
from .keyboard.section_keycode_resolver import SectionKeycodeResolver
from .notes.vibe_auto_push import defer_public_vibe_checks

import importlib as _importlib


def _facade():
    """Return the facade module src.interceptor (lazy import avoids a cycle).

    Parameters: none.
    Returns: the src.interceptor module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'interceptor')


_MODIFIER_PRESS_CODES = frozenset(
    {
        ecodes.KEY_LEFTSHIFT,
        ecodes.KEY_RIGHTSHIFT,
        ecodes.KEY_LEFTCTRL,
        ecodes.KEY_RIGHTCTRL,
        ecodes.KEY_LEFTALT,
        ecodes.KEY_RIGHTALT,
    }
)

# Playback and volume controls do not mean the user has returned to the desk.
_AFK_MEDIA_KEYS = frozenset(
    getattr(ecodes, name) for name in (
        "KEY_PLAYPAUSE", "KEY_PLAY", "KEY_PLAYCD", "KEY_PAUSE", "KEY_PAUSECD",
        "KEY_STOP", "KEY_STOPCD", "KEY_NEXT", "KEY_PREVIOUS", "KEY_NEXTSONG",
        "KEY_PREVIOUSSONG", "KEY_REWIND",
        "KEY_FASTFORWARD", "KEY_RECORD", "KEY_EJECTCD", "KEY_EJECTCLOSECD",
        "KEY_MUTE", "KEY_VOLUMEDOWN", "KEY_VOLUMEUP", "KEY_SHUFFLE",
        "KEY_REPEAT", "KEY_MEDIA_REPEAT", "KEY_MEDIA", "KEY_PLAYER", "KEY_AUDIO",
        "KEY_MICMUTE", "KEY_UNMUTE", "KEY_BASSBOOST", "KEY_FRAMEFORWARD",
        "KEY_PAUSE_RECORD", "KEY_STOP_RECORD",
    ) if hasattr(ecodes, name)
)

# Limit catch-up across reads when a slow repaint has already delayed input.
_BROWSE_REPEAT_MAX_AGE_SECONDS = 0.080

