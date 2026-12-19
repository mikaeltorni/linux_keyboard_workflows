"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor.py (SRP split): execute.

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

from .interceptor_PointerCapture import PointerCapture


def _impl_HotkeyInterceptor__input_device_paths(self):
    """Return physical keyboard-capable paths used to detect hotplug.

    Joysticks, pointer-only nodes, bootloaders, and py-evdev relay outputs
    may be recreated without a physical keyboard changing. Their lifecycle
    must not reset an active notes editor. Newly observed paths are probed
    and cached; unchanged paths require only the existing ``list_devices``
    topology check.
    """
    current_paths = set(_facade().list_devices())
    known_paths = set(self._input_path_keyboard_capability) | set(
        self._input_path_probe_retry_after
    )
    stale_paths = known_paths - current_paths
    for path in stale_paths:
        self._input_path_keyboard_capability.pop(path, None)
        self._input_path_probe_retry_after.pop(path, None)

    now = _facade().time.monotonic()
    unclassified_paths = current_paths - set(self._input_path_keyboard_capability)
    for path in sorted(unclassified_paths):
        if now < self._input_path_probe_retry_after.get(path, 0.0):
            continue
        if path in self._own_uinput_paths:
            self._input_path_keyboard_capability[path] = False
            continue
        try:
            device = _facade().InputDevice(path)
        except OSError as error:
            self.logger.warn(
                "interceptor.py_input_topology_probe_failed",
                path=path,
                error=str(error),
            )
            self._input_path_probe_retry_after[path] = (
                now + self.INPUT_TOPOLOGY_PROBE_RETRY_SECONDS
            )
            continue
        try:
            is_keyboard = False
            name = getattr(device, "name", None) or ""
            phys = getattr(device, "phys", None) or ""
            if (
                path in self._own_uinput_paths
                or _facade().is_own_relay_output(device)
                or _facade().is_virtual_uinput_device(device)
            ):
                is_keyboard = False
            elif not name and not phys:
                # Brand-new uinput nodes can appear unnamed before udev
                # fills name/phys. Do not treat them as a keyboard hotplug.
                continue
            else:
                keycodes = device.capabilities().get(_facade().ecodes.EV_KEY, [])
                is_keyboard = _facade().has_keyboard_keycodes(keycodes)
            self._input_path_keyboard_capability[path] = is_keyboard
            self._input_path_probe_retry_after.pop(path, None)
        except OSError as error:
            self.logger.warn(
                "interceptor.py_input_topology_capability_probe_failed",
                path=path,
                error=str(error),
            )
            self._input_path_probe_retry_after[path] = (
                now + self.INPUT_TOPOLOGY_PROBE_RETRY_SECONDS
            )
        finally:
            try:
                device.close()
            except OSError as error:
                self.logger.warn(
                    "interceptor.py_input_topology_close_failed",
                    path=path,
                    error=str(error),
                )

    return {
        path
        for path in current_paths
        if self._input_path_keyboard_capability.get(path, False)
    }


def _impl_HotkeyInterceptor__release_devices(self, devices: list):
    """Best-effort ungrab and close stale handles before rediscovery.

    Args:
        devices: Devices owned by the completed forwarding session.
    """
    for dev in devices:
        path = getattr(dev, "path", "unknown")
        try:
            dev.ungrab()
        except OSError as error:
            self.logger.warn(
                "interceptor.py_keyboard_ungrab_failed",
                device=path,
                error=str(error),
            )
        try:
            dev.close()
        except OSError as error:
            self.logger.warn(
                "interceptor.py_keyboard_close_failed",
                device=path,
                error=str(error),
            )


def _impl_HotkeyInterceptor__handle_keyboard_event(self, ui: UInput, event: InputEvent):
    """Route one keyboard event and execute its resulting action.

    Args:
        ui: The keyboard forwarding uinput device.
        event: Event read from a grabbed keyboard device.
    """
    # External modal dialogs (new-project identifier) set a short-lived
    # flag so typing reaches the dialog instead of § sequence matching.
    try:
        from .keyboard_passthrough import keyboard_passthrough_enabled
        passthrough = keyboard_passthrough_enabled()
    except Exception:
        passthrough = False
    if self._input_stalled:
        raise _facade().InputForwardingStalledError("input loop exceeded stall timeout")
    if passthrough:
        self._forward_event(ui, event)
        return
    decision = self.sequence_tracker.handle_event(event)
    if self._input_stalled:
        raise _facade().InputForwardingStalledError("input loop exceeded stall timeout")
    if decision.forward_event:
        self._forward_event(ui, event)
        return
    if decision.flush_keycodes:
        self.keystroke_emitter.emit_keycodes(ui, decision.flush_keycodes)
        return
    if decision.binding:
        self._execute_binding(decision, ui)


def _impl_HotkeyInterceptor__handle_captured_pointer_event(self, capture: PointerCapture, event: InputEvent):
    """Forward pointer activity while routing only vertical wheel steps.

    Args:
        capture: Active pointer grab and its temporary forwarding uinput.
        event: Event read from a pointer grabbed for an active § menu.
    """
    assert capture.ui is not None
    if event.type == _facade().ecodes.EV_SYN:
        # evdev supplies one SYN_REPORT at the end of each physical mouse
        # packet. Preserve that boundary instead of flushing uinput after
        # every individual X/Y/button event; per-event flushes amplify
        # Python scheduling jitter into visible pointer stalls.
        if event.code == _facade().ecodes.SYN_REPORT:
            capture.ui.syn()
        return
    if event.type == _facade().ecodes.EV_REL and event.code == _facade().ecodes.REL_WHEEL:
        self._handle_keyboard_event(capture.ui, event)
        return
    # High-resolution wheel deltas accompany REL_WHEEL on modern mice. The
    # matching REL_WHEEL step drives the menu, so suppress its companion to
    # keep the focused application from scrolling underneath the overlay.
    if event.type == _facade().ecodes.EV_REL and event.code == _facade().ecodes.REL_WHEEL_HI_RES:
        return
    self._forward_captured_pointer_event(capture, event)


def _impl_HotkeyInterceptor__forward_captured_pointer_event(self, capture: PointerCapture, event: InputEvent):
    """Relay one non-wheel pointer event and remember pressed buttons.

    Args:
        capture: Active pointer grab and its temporary forwarding uinput.
        event: Movement, button, or other non-wheel input to relay.
    """
    assert capture.ui is not None
    if event.type == _facade().ecodes.EV_KEY:
        if event.value == 1:
            capture.held_button_codes.add(event.code)
        elif event.value == 0:
            capture.held_button_codes.discard(event.code)
    capture.ui.write(event.type, event.code, event.value)


def _impl_HotkeyInterceptor__grab_pointer_devices_with_retry(self, generation: int, keyboard_paths: set[str]):
    """Grab wheel devices, retrying while the § menu still wants them.

    The first attempt uses the cached discovery paths for speed. Retries
    fall back to a full re-scan so a device that re-enumerated (or whose
    previous grab is still being released asynchronously) is still found.

    Args:
        generation: Capture generation this worker was started for.
        keyboard_paths: Keyboard paths that must not be opened twice.

    Returns:
        The grabbed pointer devices, possibly empty after the deadline.
    """
    assert self.pointer_finder is not None
    with self._pointer_path_discovery_lock:
        cached_paths = self._known_pointer_paths
    deadline = _facade().time.monotonic() + self.POINTER_CAPTURE_RETRY_SECONDS
    attempt = 0
    while True:
        devices = (
            self.pointer_finder.find_pointers_at_paths(
                cached_paths,
                exclude_paths=keyboard_paths,
            )
            if attempt == 0 and cached_paths
            else self.pointer_finder.find_pointers(exclude_paths=keyboard_paths)
        )
        if devices:
            return devices
        attempt += 1
        if _facade().time.monotonic() >= deadline:
            self.logger.warn(
                "interceptor.py_pointer_capture_grab_deadline",
                attempts=attempt,
            )
            return []
        if not self._pointer_capture_request_current(generation):
            return []
        _facade().time.sleep(self.POINTER_CAPTURE_RETRY_INTERVAL_SECONDS)


def _impl_HotkeyInterceptor__pointer_capture_request_current(self, generation: int):
    """Return whether a capture worker's request is still wanted."""
    with self._pointer_capture_lock:
        return (
            self._pointer_capture_requested
            and generation == self._pointer_capture_generation
        )


def _impl_HotkeyInterceptor__release_pointer_capture_async(self, capture: PointerCapture):
    """Release temporary pointer grabs without blocking the hotkey thread."""
    _facade().threading.Thread(
        target=self._release_pointer_capture,
        args=(capture,),
        name="phrase-pointer-release",
        daemon=True,
    ).start()


def _impl_HotkeyInterceptor__release_pointer_capture(self, capture: PointerCapture):
    """Ungrab pointer devices without destroying the session uinput node."""
    self._release_pointer_buttons(capture)
    self._release_pointer_devices(capture.devices)


def _impl_HotkeyInterceptor__release_pointer_buttons(self, capture: PointerCapture):
    """Release any pointer buttons held on the forwarding uinput.

    Args:
        capture: Pointer capture whose virtual device is about to close.
    """
    if capture.ui is None or not capture.held_button_codes:
        return
    held = sorted(capture.held_button_codes)
    self.logger.info(
        "interceptor.py_pointer_buttons_released",
        button_codes=held,
    )
    for code in held:
        try:
            capture.ui.write(_facade().ecodes.EV_KEY, code, 0)
        except OSError as error:
            self.logger.warn(
                "interceptor.py_pointer_button_release_failed",
                button_code=code,
                error=str(error),
            )
    try:
        capture.ui.syn()
    except OSError as error:
        self.logger.warn(
            "interceptor.py_pointer_button_release_syn_failed",
            error=str(error),
        )
    capture.held_button_codes.clear()


def _impl_HotkeyInterceptor__release_pointer_devices(self, devices: list):
    """Best-effort ungrab and close pointer devices on a worker thread."""
    for device in devices:
        try:
            device.ungrab()
        except OSError as error:
            self.logger.warn(
                "interceptor.py_pointer_ungrab_failed",
                device=getattr(device, "path", "unknown"),
                error=str(error),
            )

        try:
            device.close()
        except OSError as error:
            self.logger.warn(
                "interceptor.py_pointer_close_failed",
                device=getattr(device, "path", "unknown"),
                error=str(error),
            )


def _impl_HotkeyInterceptor__register_caps_lock_reader(self, devices: list):
    """Teach the emitter to read the live Caps Lock state from the keyboards.

    Caps Lock inverts the case of alphabetic keys at the kernel level, so
    without compensation a configured phrase would be typed with inverted
    case. The emitter uses this reader to detect the state and cancel it
    out, guaranteeing the typed result matches the config exactly.

    Args:
        devices: The grabbed keyboard devices whose LED state is polled for
            the live Caps Lock status.
    """
    self.log_entry(
        "interceptor.py__register_caps_lock_reader",
        device_count=len(devices),
    )

    def caps_lock_active() -> bool:
        for dev in devices:
            try:
                if _facade().ecodes.LED_CAPSL in dev.leds():
                    return True
            except OSError:
                continue
        return False

    self.keystroke_emitter.set_caps_lock_reader(caps_lock_active)


def _impl_HotkeyInterceptor__pointer_relay_capabilities(self):
    """Return a static wheel/pointer cap set for the process-lived relay.

    Used at session start before any physical mouse is grabbed so the
    virtual node exists before the first notes menu.
    """
    keys = [
        _facade().ecodes.BTN_LEFT,
        _facade().ecodes.BTN_RIGHT,
        _facade().ecodes.BTN_MIDDLE,
        _facade().ecodes.BTN_SIDE,
        _facade().ecodes.BTN_EXTRA,
    ]
    rel = [_facade().ecodes.REL_X, _facade().ecodes.REL_Y, _facade().ecodes.REL_WHEEL, _facade().ecodes.REL_HWHEEL]
    for name in ("REL_WHEEL_HI_RES", "REL_HWHEEL_HI_RES"):
        code = getattr(_facade().ecodes, name, None)
        if code is not None:
            rel.append(code)
    return {_facade().ecodes.EV_KEY: keys, _facade().ecodes.EV_REL: rel}


def _impl_HotkeyInterceptor__forward_event(self, ui: UInput, event: InputEvent):
    """Forward a normal keyboard event through uinput.

    Args:
        ui: The uinput device used to emit the event.
        event: The evdev input event to forward.
    """
    self.log_verbose(
        "interceptor.py__forward_event",
        event_type=getattr(event, "type", None),
        event_code=getattr(event, "code", None),
        event_value=getattr(event, "value", None),
    )
    if event.type == _facade().ecodes.EV_KEY:
        self._forward_key_event(ui, event)
        return
    # Non-EV_KEY events (e.g., EV_ABS) are forwarded directly
    ui.write(event.type, event.code, event.value)
    ui.syn()


def _impl_HotkeyInterceptor__forward_key_event(self, ui: UInput, event: InputEvent):
    """Emit a clean key event, tracking held state so releases never get lost.

    Every forwarded press is remembered in :attr:`_held_keycodes` and every
    release clears it, so the teardown path can release whatever is still
    down. An autorepeat (value 2) for a key we have no press on record for is
    promoted to a press: it means the key is physically held (e.g. it was
    being held across a device reconnect, or its press was swallowed by a
    just-finished capture), so emitting a real press makes the OS track it as
    down and guarantees the eventual release balances it — instead of the
    display server seeing an orphan repeat and never getting a matching
    release, which is what leaves the key stuck.

    Args:
        ui: The uinput device used to emit the event.
        event: The evdev key event whose code and value are re-emitted.
    """
    code = event.code
    value = event.value
    if value == 2 and code not in self._held_keycodes:
        value = 1
    self.log_verbose(
        "interceptor.py__forward_key_event",
        event_code=code,
        event_value=value,
        original_value=event.value,
    )
    if value == 1:
        self._held_keycodes.add(code)
    elif value == 0:
        self._held_keycodes.discard(code)
    ui.write(_facade().ecodes.EV_KEY, code, value)
    ui.syn()


def _impl_HotkeyInterceptor__release_held_keys(self, ui: UInput):
    """Emit a release for every key still held on the uinput device.

    Called when a device session ends so no key is left pressed on the
    virtual device the OS is about to lose track of. Best-effort: a failing
    write is logged and the remaining keys are still attempted.

    Args:
        ui: The uinput device to emit the releases through, before it closes.
    """
    if not self._held_keycodes:
        return
    held = sorted(self._held_keycodes)
    self.log_entry("interceptor.py__release_held_keys", held=held)
    for code in held:
        try:
            ui.write(_facade().ecodes.EV_KEY, code, 0)
        except OSError as error:
            self.logger.warn(
                "interceptor.py_release_held_key_failed",
                keycode=code,
                error=str(error),
            )
    try:
        ui.syn()
    except OSError as error:
        self.logger.warn(
            "interceptor.py_release_held_syn_failed",
            error=str(error),
        )
    self._held_keycodes.clear()


def _impl_HotkeyInterceptor__execute_binding(self, decision: SequenceDecision, ui: UInput):
    """Delegate a matched binding to the hotkey handler.

    Args:
        decision: The routing decision carrying the matched binding and any
            command text submitted via the command overlay.
        ui: The uinput device passed to the handler for synthetic keystrokes.
    """
    if not decision.binding:
        return
    self.log_entry(
        "interceptor.py__execute_binding",
        binding_sequence=decision.binding.sequence,
        binding_action=decision.binding.action,
        binding_path=decision.binding.path,
        command_text_length=(
            len(decision.command_text) if decision.command_text is not None else None
        ),
    )
    self.hotkey_handler.handle(decision.binding, ui, command_text=decision.command_text)


