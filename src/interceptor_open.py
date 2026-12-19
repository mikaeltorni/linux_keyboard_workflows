"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor.py (SRP split): open.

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


def _open_terminal_review_socket(runtime: str) -> socket.socket | None:
    """Bind the nonblocking input-loop endpoint used by ACC review controls.

    Parameters: runtime - runtime directory identifying the desktop session.
    Returns: the bound socket, or None when unavailable.
    """
    print(f"runtime={runtime}")
    from .overlay.review_button import review_address
    address = review_address(runtime)
    listener = None
    try:
        listener = _facade().socket.socket(_facade().socket.AF_UNIX, _facade().socket.SOCK_DGRAM | _facade().socket.SOCK_NONBLOCK)
        listener.setsockopt(_facade().socket.SOL_SOCKET, _facade().socket.SO_PASSCRED, 1)
        listener.bind(address)
    except OSError:
        if listener is not None:
            listener.close()
        listener = None
    print(listener)
    return listener

def _read_terminal_review_request(listener: socket.socket) -> str | dict[str, str] | tuple[str, str] | None:
    """Read a review, close request, or hover from a process owned by this user.

    Parameters: listener - nonblocking Unix datagram endpoint.
    Returns: a review identity, an editor, decline, queue or close action, a hover target (empty when cleared), or None.
    """
    print(f"listener={listener}")
    # This runs on the input thread, including for recurring hover updates.
    message = None
    credentials = _facade().struct.Struct("iII")
    try:
        payload, ancillary, flags, _ = listener.recvmsg(4096, _facade().socket.CMSG_SPACE(credentials.size))
        if not flags & (_facade().socket.MSG_TRUNC | _facade().socket.MSG_CTRUNC):
            for level, kind, value in ancillary:
                if level == _facade().socket.SOL_SOCKET and kind == _facade().socket.SCM_CREDENTIALS:
                    _pid, uid, _gid = credentials.unpack(value)
                    if uid == _facade().os.getuid():
                        text = payload.decode()
                        if text.startswith("hover\n"):
                            target = _facade().json.loads(text[6:])
                            if target is None:
                                message = {}
                            elif isinstance(target, dict) and all(
                                isinstance(target.get(key), str)
                                for key in ("session_id", "tmux_name", "title", "kind", "worktree")
                            ) and target["session_id"] and target["tmux_name"]:
                                message = target
                        elif text in ("review-queue", "review-editor", "review-decline", "clear-failed-jobs"):
                            message = (text, "")
                        elif text.startswith("close\n"):
                            tmux_name = text[6:]
                            if tmux_name.startswith("acc-") and tmux_name.isprintable():
                                message = ("close", tmux_name)
                        elif text and text.isprintable():
                            message = text
    except (OSError, ValueError, _facade().struct.error):
        pass
    print(message)
    return message

def _open_relay_uinput(capabilities, name: str) -> UInput:
    """Create a forwarding uinput node, or a stub when pytest is running.

    A real ``section-interceptor`` hotplug into Xorg starts mutter's NVIDIA
    DFP probe loop. The test suite must never open ``/dev/uinput``.

    Args:
        capabilities: evdev capability mapping for the virtual device.
        name: Production uinput name.

    Returns:
        A real ``UInput`` in normal runs, or a write/close no-op under pytest.
    """
    if (
        _facade().os.environ.get("PYTEST_CURRENT_TEST")
        and getattr(_facade().UInput, "__module__", "") == "evdev.uinput"
    ):
        stub = type("StubUInput", (), {})()
        stub.device = type("Dev", (), {"path": "/dev/input/event-fake-uinput"})()
        stub.fd = -1
        stub.close = lambda: None
        stub.write = lambda *args, **kwargs: None
        stub.syn = lambda: None
        return stub  # type: ignore[return-value]
    return _facade().UInput(capabilities, name=name)

def _order_keyboard_batch(events: Iterable[InputEvent]) -> list[InputEvent]:
    """Return ``events`` with modifier presses moved before other keys.

    evdev can deliver a Shift+Delete chord with Delete before Shift in the
    same ``read()`` batch; routing Delete first leaves modifier trackers blind
    to the held Shift. Notes mode relies on that state for Shift+Delete.
    ``device.read()`` yields a generator, so the batch is materialized first.
    """
    batch = list(events)
    if len(batch) <= 1:
        return batch
    modifier_presses: list[_facade().InputEvent] = []
    rest: list[_facade().InputEvent] = []
    for event in batch:
        if (
            event.type == _facade().ecodes.EV_KEY
            and event.value == 1
            and event.code in _facade()._MODIFIER_PRESS_CODES
        ):
            modifier_presses.append(event)
        else:
            rest.append(event)
    if not modifier_presses:
        return batch
    return modifier_presses + rest

