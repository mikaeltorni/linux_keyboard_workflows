"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor.py (SRP split): remember.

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


def _impl_HotkeyInterceptor__signal_external_edit_wakeup(self):
    """Wake the event loop so a finished VS Code edit closes on the hotkey thread."""
    try:
        _facade().os.write(self._wakeup_write, b"\0")
    except OSError as error:
        self.logger.warn(
            "interceptor.py:external_edit_wakeup",
            error=str(error),
        )


def _impl_HotkeyInterceptor_run(self):
    """Continuously intercept events, rediscovering keyboards after removal."""
    self.log_entry("interceptor.py_run")

    print("Starting § hotkey interceptor with evdev/uinput.")
    print("Press Ctrl+C to exit.\n")

    pre_device_candidates = self.section_keycode_resolver.pre_device_candidates(
        configured_keycodes=self._configured_section_keycodes,
        translator=self.translator,
    )
    self._announce_bindings()

    self.sequence_tracker.attach_external_edit_wakeup(
        self._signal_external_edit_wakeup
    )
    if self.api_command_executor is not None:
        self.api_command_executor.set_wakeup(self._signal_external_edit_wakeup)

    waiting_logged = False
    while True:
        try:
            keyboards = self.keyboard_finder.find_keyboards(
                preferred_keycodes=pre_device_candidates
            )
            # Pointer devices stay ungrabbed until a § menu actually needs
            # vertical-wheel navigation. See _request_pointer_capture.
            devices = keyboards
        except _facade().NoKeyboardDevicesError:
            if not waiting_logged:
                self.logger.warn(
                    "interceptor.py_keyboard_waiting",
                    retry_seconds=self.RECONNECT_DELAY_SECONDS,
                )
                waiting_logged = True
            _facade().time.sleep(self.RECONNECT_DELAY_SECONDS)
            continue

        waiting_logged = False
        self._announce_devices(devices)
        self._resolve_section_codes_for_devices(keyboards)
        self._request_pointer_path_discovery({dev.path for dev in keyboards})
        self.logger.info(
            "interceptor.py_keyboard_connected",
            devices=[getattr(dev, "path", "unknown") for dev in devices],
        )
        reconnect_requested = False
        reconnect_reason: str | None = None
        try:
            self._run_device_session(devices)
        except _facade().InputForwardingStalledError as error:
            self.logger.warn(
                "interceptor.py_input_forwarding_stalled",
                reason=str(error),
            )
        except _facade().KeyboardTopologyChangedError as error:
            reconnect_requested = True
            reconnect_reason = str(error)
            self.logger.warn(
                "interceptor.py_keyboard_rediscovery_requested",
                reason=reconnect_reason,
            )
        finally:
            self._release_devices(devices)

        # A normally-returning event loop is useful for bounded callers and
        # tests. Only a detected removal initiates automatic rediscovery.
        if not reconnect_requested:
            self._close_keyboard_forwarding_ui()
            self._close_pointer_forwarding_ui()
            return
        # The old devices are ungrabbed before overlay/controller cleanup:
        # even if a UI helper stalls, physical input is already back under
        # the desktop's control instead of being trapped in this process.
        assert reconnect_reason is not None
        self.sequence_tracker.reset_after_input_loss(reason=reconnect_reason)


def _impl_HotkeyInterceptor__run_device_session(self, keyboards: list):
    """Run one uinput forwarding session for the currently grabbed devices.

    Args:
        keyboards: Open and exclusively grabbed evdev keyboard devices.
    """
    self._register_caps_lock_reader(keyboards)
    self._held_keycodes.clear()
    ui = self._ensure_keyboard_forwarding_ui(keyboards)
    # Create the wheel relay now so the first notes-menu open does not
    # udev-add a mouse two hours into a session (NVIDIA RandR probe loop).
    self._ensure_pointer_forwarding_ui([])
    # Snapshot after our nodes are registered as non-keyboards so the
    # relay outputs cannot look like a newly plugged physical keyboard.
    watched_paths = self._input_device_paths()
    try:
        self._event_loop(keyboards, ui, watched_paths=watched_paths)
    finally:
        # Release anything still held before this session drops the
        # physical grabs. Do not destroy the process-lived uinput nodes.
        self._release_held_keys(ui)


def _impl_HotkeyInterceptor__watch_media_devices(self, stop: threading.Event):
    """Observe media-capable devices without grabbing or modifying their events.

    Parameters: self - interceptor; stop - signal ending the observer.
    Returns: None when the observer stops.
    """
    print(f"self={self} stop={stop}")
    runtime = _facade().os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{_facade().os.getuid()}")
    address = "\0acc-afk-" + _facade().hashlib.sha256(_facade().os.fsencode(runtime)).hexdigest()
    devices = {}
    sender = None
    try:
        sender = _facade().socket.socket(_facade().socket.AF_UNIX, _facade().socket.SOCK_DGRAM | _facade().socket.SOCK_NONBLOCK)
        next_scan = 0.0
        while not stop.is_set():
            now = _facade().time.monotonic()
            if now >= next_scan:
                paths = set(_facade().list_devices())
                for path in set(devices) - paths:
                    devices.pop(path).close()
                for path in paths - set(devices):
                    device = None
                    try:
                        device = _facade().InputDevice(path)
                        keys = device.capabilities().get(_facade().ecodes.EV_KEY, [])
                        if not _facade().is_virtual_uinput_device(device) and not _facade().is_own_relay_output(device) and _facade()._AFK_MEDIA_KEYS.intersection(keys):
                            devices[path] = device
                            device = None
                    except OSError:
                        pass
                    finally:
                        if device is not None:
                            device.close()
                next_scan = now + 2
            try:
                ready, _, _ = _facade().media_select(list(devices.values()), [], [], 0.25)
                for device in ready:
                    if any(event.type == _facade().ecodes.EV_KEY and event.code in _facade()._AFK_MEDIA_KEYS for event in device.read()):
                        try:
                            sender.sendto(f"media:{_facade().time.monotonic():.6f}".encode(), address)
                        except OSError:
                            pass
            except OSError:
                for device in devices.values():
                    device.close()
                devices.clear()
                next_scan = 0.0
    finally:
        for device in devices.values():
            device.close()
        if sender is not None:
            sender.close()
    print(None)


def _impl_HotkeyInterceptor__watch_input_progress(self, keyboards: list, ui: UInput, active_capture: list[PointerCapture | None], last_progress: list[float], stop: threading.Event, stalled: threading.Event, input_thread_id: int):
    """Release evdev grabs if the input thread stops making progress.

    The desktop receives physical events directly after ungrab, even if the
    Python handler remains blocked. Only the main input thread may resume
    routing or create a new session.

    Args:
        keyboards: Physical keyboard handles owned by this session.
        ui: Virtual keyboard used to release any forwarded held keys.
        active_capture: Current menu pointer capture, if any.
        last_progress: Monotonic time last updated by the input thread.
        stop: Set when the input loop exits normally.
        stalled: Set when the watchdog releases the physical grabs.
        input_thread_id: Thread id used to log the stalled call stack.
    """
    while not stop.wait(self.INPUT_STALL_CHECK_SECONDS):
        elapsed = _facade().time.monotonic() - last_progress[0]
        if elapsed < self.INPUT_STALL_TIMEOUT_SECONDS:
            continue
        stalled.set()
        self._input_stalled = True
        capture = active_capture[0]
        pending = self._pending_pointer_capture
        devices = list(keyboards)
        if capture is not None:
            devices.extend(capture.devices)
        if pending is not None and pending is not capture:
            devices.extend(pending.devices)
        # Release before logging: a failing disk or blocked log sink must
        # never delay returning keyboard control to the desktop.
        release_errors = []
        for device in devices:
            try:
                device.ungrab()
            except OSError as error:
                release_errors.append(
                    (getattr(device, "path", "unknown"), str(error))
                )
                try:
                    device.close()
                except OSError:
                    pass
        self._release_held_keys(ui)
        frame = _facade().sys._current_frames().get(input_thread_id)
        stack = (
            [
                f"{_facade().os.path.basename(item.filename)}:{item.name}"
                for item in _facade().traceback.extract_stack(frame)[-20:]
            ]
            if frame is not None
            else []
        )
        self.logger.warn(
            "interceptor.py_input_stall_grabs_released",
            elapsed_seconds=round(elapsed, 2),
            devices=[getattr(device, "path", "unknown") for device in devices],
            release_errors=release_errors,
            input_stack=stack,
        )
        return


def _impl_HotkeyInterceptor__wheel_capture_active(self):
    """Return whether the tracker currently owns vertical wheel navigation."""
    return getattr(self.sequence_tracker, "wheel_capture_active", False) is True


def _impl_HotkeyInterceptor__sync_pointer_capture(self, fd_to_device: dict[int, object], pointer_fds: set[int], capture: PointerCapture | None, keyboard_paths: set[str]):
    """Attach or detach the asynchronous pointer capture for the § menu."""
    if self._wheel_capture_active():
        if capture is None:
            self._request_pointer_capture(keyboard_paths)
        pending = self._take_pending_pointer_capture()
        if capture is None and pending is not None:
            for device in pending.devices:
                fd_to_device[device.fd] = device
                pointer_fds.add(device.fd)
            self.logger.info(
                "interceptor.py_pointer_capture_attached",
                devices=[device.path for device in pending.devices],
            )
            return pending
        return capture

    self._cancel_pointer_capture_request()
    return self._detach_pointer_capture(
        capture, fd_to_device, pointer_fds
    )


def _impl_HotkeyInterceptor__request_pointer_capture(self, keyboard_paths: set[str]):
    """Start background wheel-device discovery once for an active § menu."""
    if self.pointer_finder is None:
        return
    with self._pointer_capture_lock:
        self._pointer_capture_requested = True
        if (
            self._pointer_capture_starting
            or self._pointer_capture_attempted
            or self._pending_pointer_capture is not None
        ):
            return
        self._pointer_capture_attempted = True
        self._pointer_capture_starting = True
        generation = self._pointer_capture_generation
    self.logger.info(
        "interceptor.py_pointer_capture_requested",
        excluded_paths=sorted(keyboard_paths),
    )
    worker = _facade().threading.Thread(
        target=self._capture_pointers_in_background,
        args=(generation, keyboard_paths),
        name="phrase-pointer-capture",
        daemon=True,
    )
    worker.start()


def _impl_HotkeyInterceptor__request_pointer_path_discovery(self, keyboard_paths: set[str]):
    """Discover wheel paths once in the background without grabbing them."""
    if self.pointer_finder is None:
        return
    with self._pointer_path_discovery_lock:
        if self._pointer_path_discovery_started or self._known_pointer_paths is not None:
            return
        self._pointer_path_discovery_started = True
    _facade().threading.Thread(
        target=self._discover_pointer_paths_in_background,
        args=(keyboard_paths,),
        name="phrase-pointer-discovery",
        daemon=True,
    ).start()


def _impl_HotkeyInterceptor__take_pending_pointer_capture(self):
    """Return a worker-created pointer capture for attachment on this thread."""
    with self._pointer_capture_lock:
        capture = self._pending_pointer_capture
        self._pending_pointer_capture = None
        return capture


def _impl_HotkeyInterceptor__remember_own_uinput(self, ui: UInput):
    """Record a relay node so topology monitoring never treats it as a keyboard."""
    device = getattr(ui, "device", None)
    path = getattr(device, "path", None)
    if path:
        self._own_uinput_paths.add(path)
        self._input_path_keyboard_capability[path] = False


def _impl_HotkeyInterceptor__required_forward_keycodes(self):
    """Return baseline keys that must always be available on the uinput device."""
    self.log_entry("interceptor.py__required_forward_keycodes")
    return {
        _facade().ecodes.KEY_BACKSPACE,
        _facade().ecodes.KEY_DELETE,
        _facade().ecodes.KEY_SPACE,
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
        _facade().ecodes.KEY_LEFTSHIFT,
        _facade().ecodes.KEY_RIGHTSHIFT,
    }


def _impl_HotkeyInterceptor__resolve_section_codes_for_devices(self, devices: list):
    """Resolve the union of section key codes supported by all keyboards.

    Args:
        devices: The grabbed keyboard devices to probe, in priority order.

    Returns:
        Sorted section key codes resolved across every keyboard, falling
        back to configured codes when no device yields a resolution.
    """
    self.log_entry(
        "interceptor.py__resolve_section_codes_for_devices",
        device_count=len(devices),
    )
    resolved_codes: set[int] = set()
    for dev in devices:
        resolved_codes.update(
            self.section_keycode_resolver.resolve_for_device(
                configured_keycodes=self._configured_section_keycodes,
                device=dev,
                translator=self.translator,
            )
        )
    resolved = sorted(resolved_codes or self._configured_section_keycodes)
    self.section_keycodes = resolved
    self.sequence_tracker.update_section_keycodes(resolved)
    print(
        "Listening for section keycodes:",
        ", ".join(self.section_keycode_resolver.codes_to_names(resolved)),
    )
    return resolved


