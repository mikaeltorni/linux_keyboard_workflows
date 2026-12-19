"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor.py (SRP split): announce.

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


def _impl_HotkeyInterceptor__event_loop(self, devices: list, ui: UInput, watched_paths: set[str] | None=None):
    """Fan in grabbed input and report activity without blocking forwarding.

    Parameters: self - interceptor; devices - grabbed keyboards; ui - forwarding device; watched_paths - optional topology snapshot.
    Returns: None when the loop exits.
    """
    print(f"self={self} devices={devices} ui={ui} watched_paths={watched_paths}")
    runtime = _facade().os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{_facade().os.getuid()}")
    activity_address = "\0acc-afk-" + _facade().hashlib.sha256(_facade().os.fsencode(runtime)).hexdigest()
    try:
        activity_sender = _facade().socket.socket(_facade().socket.AF_UNIX, _facade().socket.SOCK_DGRAM | _facade().socket.SOCK_NONBLOCK)
    except OSError:
        activity_sender = None
    review_listener = _facade()._open_terminal_review_socket(runtime)
    self.log_entry("interceptor.py__event_loop", device_count=len(devices))
    fd_to_device = {dev.fd: dev for dev in devices}
    pointer_fds: set[int] = set()
    pointer_capture: _facade().PointerCapture | None = None
    last_progress = [_facade().time.monotonic()]
    active_capture: list[_facade().PointerCapture | None] = [None]
    stop_watchdog = _facade().threading.Event()
    stalled = _facade().threading.Event()
    watchdog: _facade().threading.Thread | None = None
    self._input_stalled = False
    media_observer = None
    if watched_paths is not None:
        media_observer = _facade().threading.Thread(target=self._watch_media_devices, args=(stop_watchdog,), name="phrase-media-observer", daemon=True)
        media_observer.start()
        watchdog = _facade().threading.Thread(
            target=self._watch_input_progress,
            args=(
                devices,
                ui,
                active_capture,
                last_progress,
                stop_watchdog,
                stalled,
                _facade().threading.get_ident(),
            ),
            name="phrase-input-watchdog",
            daemon=True,
        )
        watchdog.start()
    vibe_checks = _facade().defer_public_vibe_checks.set(True)
    try:
        while True:
            if stalled.is_set():
                raise _facade().InputForwardingStalledError("input loop exceeded stall timeout")
            pointer_capture = self._sync_pointer_capture(
                fd_to_device=fd_to_device,
                pointer_fds=pointer_fds,
                capture=pointer_capture,
                keyboard_paths={dev.path for dev in devices},
            )
            if stalled.is_set():
                raise _facade().InputForwardingStalledError("input loop exceeded stall timeout")
            active_capture[0] = pointer_capture
            last_progress[0] = _facade().time.monotonic()
            watched_fds = list(fd_to_device) + [self._wakeup_read]
            if review_listener is not None:
                watched_fds.insert(0, review_listener.fileno())
            try:
                ready_fds, _, _ = _facade().select.select(
                    watched_fds,
                    [],
                    [],
                    self.RECONNECT_DELAY_SECONDS if watched_paths is not None else None,
                )
            except OSError as error:
                if stalled.is_set():
                    raise _facade().InputForwardingStalledError(
                        "input loop exceeded stall timeout"
                    ) from error
                raise _facade().KeyboardTopologyChangedError(str(error)) from error
            if stalled.is_set():
                raise _facade().InputForwardingStalledError("input loop exceeded stall timeout")
            if watched_paths is not None:
                current_paths = self._input_device_paths()
                if stalled.is_set():
                    raise _facade().InputForwardingStalledError("input loop exceeded stall timeout")
                if current_paths != watched_paths:
                    self.logger.warn(
                        "interceptor.py_keyboard_topology_diff",
                        added=sorted(current_paths - watched_paths),
                        removed=sorted(watched_paths - current_paths),
                    )
                    raise _facade().KeyboardTopologyChangedError(
                        "input device topology changed"
                    )
            last_progress[0] = _facade().time.monotonic()
            if not ready_fds:
                if watched_paths is None:
                    break
                continue
            for fd in ready_fds:
                if review_listener is not None and fd == review_listener.fileno():
                    for _ in range(16):
                        message = _facade()._read_terminal_review_request(review_listener)
                        if message is None:
                            break
                        if isinstance(message, dict):
                            self.sequence_tracker.set_acc_hover_target(message)
                        elif message == ("review-decline", ""):
                            self.sequence_tracker.request_review_decline()
                        elif message == ("review-editor", ""):
                            self.sequence_tracker.open_review_editor()
                        elif message == ("review-queue", ""):
                            self.sequence_tracker.open_queued_push_review()
                        elif message == ("clear-failed-jobs", ""):
                            self.sequence_tracker.clear_failed_jobs()
                        elif isinstance(message, tuple):
                            self.sequence_tracker.open_acc_session_close(message[1])
                        else:
                            self.sequence_tracker.open_acc_session_review(message)
                    continue
                if fd == self._wakeup_read:
                    try:
                        while _facade().os.read(self._wakeup_read, 64):
                            pass
                    except BlockingIOError:
                        pass
                    self.sequence_tracker.drain_external_edit_completion()
                    self.sequence_tracker.drain_agent_monitor_refresh()
                    if self.api_command_executor is not None:
                        self.sequence_tracker.drain_api_command(ui)
                    last_progress[0] = _facade().time.monotonic()
                    continue
                dev = fd_to_device[fd]
                try:
                    events = dev.read()
                except BlockingIOError:
                    continue
                except OSError as error:
                    if stalled.is_set():
                        raise _facade().InputForwardingStalledError(
                            "input loop exceeded stall timeout"
                        ) from error
                    path = getattr(dev, "path", "unknown")
                    raise _facade().KeyboardTopologyChangedError(
                        f"{path}: {error}"
                    ) from error
                if stalled.is_set():
                    raise _facade().InputForwardingStalledError("input loop exceeded stall timeout")
                if not events:
                    path = getattr(dev, "path", "unknown")
                    raise _facade().KeyboardTopologyChangedError(f"{path}: device reached EOF")
                events = list(events)
                activity_events = [event for event in events
                                   if event.type in (_facade().ecodes.EV_KEY, _facade().ecodes.EV_REL, _facade().ecodes.EV_ABS)]
                if activity_sender is not None and activity_events:
                    media_only = all(event.type == _facade().ecodes.EV_KEY and event.code in _facade()._AFK_MEDIA_KEYS
                                     for event in activity_events)
                    try:
                        activity_sender.sendto(f"media:{_facade().time.monotonic():.6f}".encode() if media_only else b"activity", activity_address)
                    except OSError:
                        pass
                if fd in pointer_fds:
                    assert pointer_capture is not None and pointer_capture.ui is not None
                    for ev in events:
                        if stalled.is_set():
                            raise _facade().InputForwardingStalledError(
                                "input loop exceeded stall timeout"
                            )
                        self._handle_captured_pointer_event(pointer_capture, ev)
                        last_progress[0] = _facade().time.monotonic()
                    continue
                ordered = _facade()._order_keyboard_batch(events)
                last_arrow_release = {
                    event.code: index
                    for index, event in enumerate(ordered)
                    if event.type == _facade().ecodes.EV_KEY
                    and event.value == 0
                    and event.code in _facade().BROWSE_ARROW_KEYCODES
                }
                for index, ev in enumerate(ordered):
                    if stalled.is_set():
                        raise _facade().InputForwardingStalledError(
                            "input loop exceeded stall timeout"
                        )
                    # evdev uses wall-clock timestamps by default. A repeat
                    # already followed by key-up in this read is obsolete
                    # even if its timestamp is recent.
                    if (
                        ev.type == _facade().ecodes.EV_KEY
                        and ev.value == 2
                        and ev.code in _facade().BROWSE_ARROW_KEYCODES
                        and (
                            index < last_arrow_release.get(ev.code, -1)
                            or 0 < ev.timestamp()
                            < _facade().time.time() - _facade()._BROWSE_REPEAT_MAX_AGE_SECONDS
                        )
                        and self.sequence_tracker.can_discard_browse_arrow_repeat(ev.code)
                        and not _facade().keyboard_passthrough_enabled()
                    ):
                        continue
                    if (ev.type == _facade().ecodes.EV_KEY and ev.code == _facade().REVIEW_RETURN_KEYCODE
                            and not _facade().keyboard_passthrough_enabled()
                            and self.sequence_tracker.handle_review_return(ev)):
                        continue
                    self._handle_keyboard_event(ui, ev)
                    last_progress[0] = _facade().time.monotonic()
    finally:
        _facade().defer_public_vibe_checks.reset(vibe_checks)
        if review_listener is not None:
            review_listener.close()
        if activity_sender is not None:
            activity_sender.close()
        stop_watchdog.set()
        if watchdog is not None:
            watchdog.join(timeout=0.5)
        if media_observer is not None:
            media_observer.join(timeout=0.5)
        self._detach_pointer_capture(
            pointer_capture, fd_to_device, pointer_fds
        )
        self._cancel_pointer_capture_request()
    print(None)


def _impl_HotkeyInterceptor__discover_pointer_paths_in_background(self, keyboard_paths: set[str]):
    """Cache physical wheel paths without observing mouse events."""
    paths: list[str] = []
    try:
        assert self.pointer_finder is not None
        paths = self.pointer_finder.discover_pointer_paths(
            exclude_paths=keyboard_paths
        )
    except OSError as error:
        self.logger.warn(
            "interceptor.py_pointer_path_discovery_failed",
            error=str(error),
        )
    with self._pointer_path_discovery_lock:
        self._known_pointer_paths = paths
        self._pointer_path_discovery_started = False
    self.logger.info(
        "interceptor.py_pointer_path_discovery_ready",
        path_count=len(paths),
    )


def _impl_HotkeyInterceptor__capture_pointers_in_background(self, generation: int, keyboard_paths: set[str]):
    """Grab wheel devices and build their relay outside the hotkey thread."""
    capture: _facade().PointerCapture | None = None
    devices: list = []
    retry_armed = False
    try:
        devices = self._grab_pointer_devices_with_retry(generation, keyboard_paths)
        if devices:
            capture = _facade().PointerCapture(
                devices=devices,
                ui=self._ensure_pointer_forwarding_ui(devices),
            )
    except OSError as error:
        self.logger.warn(
            "interceptor.py_pointer_capture_failed",
            error=str(error),
        )
        self._release_pointer_devices(devices)

    with self._pointer_capture_lock:
        current = (
            self._pointer_capture_requested
            and generation == self._pointer_capture_generation
            and not self._input_stalled
        )
        if generation == self._pointer_capture_generation:
            self._pointer_capture_starting = False
        if current:
            # A menu can remain open after every candidate was temporarily
            # busy (for example while another relay is rebuilding its
            # uinput node). Do not leave the request latched in the
            # attempted state; the next event-loop tick must be able to
            # retry without requiring the user to close and reopen §.
            if capture is None:
                self._pointer_capture_attempted = False
                retry_armed = True
            self._pending_pointer_capture = capture
            capture = None
    if capture is None:
        if retry_armed:
            self.logger.info(
                "interceptor.py_pointer_capture_retry_armed",
                retry_seconds=self.POINTER_CAPTURE_RETRY_SECONDS,
                device_count=len(devices),
            )
        self.logger.info(
            "interceptor.py_pointer_capture_ready",
            device_count=len(devices),
        )
    if capture is not None:
        self._release_pointer_capture_async(capture)
    self._signal_external_edit_wakeup()


def _impl_HotkeyInterceptor__cancel_pointer_capture_request(self):
    """Cancel a pending wheel capture and release any worker result safely."""
    with self._pointer_capture_lock:
        if (
            not self._pointer_capture_requested
            and not self._pointer_capture_starting
            and self._pending_pointer_capture is None
        ):
            return
        self._pointer_capture_requested = False
        self._pointer_capture_generation += 1
        self._pointer_capture_starting = False
        self._pointer_capture_attempted = False
        pending = self._pending_pointer_capture
        self._pending_pointer_capture = None
    if pending is not None:
        self._release_pointer_capture_async(pending)


def _impl_HotkeyInterceptor__detach_pointer_capture(self, capture: PointerCapture | None, fd_to_device: dict[int, object], pointer_fds: set[int]):
    """Remove pointer fds immediately and release their grab asynchronously."""
    if capture is None:
        return None
    for device in capture.devices:
        fd_to_device.pop(device.fd, None)
        pointer_fds.discard(device.fd)
    self.logger.info(
        "interceptor.py_pointer_capture_detached",
        devices=[device.path for device in capture.devices],
    )
    self._release_pointer_capture_async(capture)
    return None


def _impl_HotkeyInterceptor__ensure_keyboard_forwarding_ui(self, keyboards: list):
    """Return the process-lived keyboard uinput, creating it once.

    Args:
        keyboards: Grabbed keyboard devices whose capabilities seed a new node.

    Returns:
        The shared ``section-interceptor`` uinput device.
    """
    if self._keyboard_forwarding_ui is None:
        self._keyboard_forwarding_ui = _facade()._open_relay_uinput(
            self._build_uinput_capabilities(keyboards),
            _facade().FORWARDING_DEVICE_NAME,
        )
        self._remember_own_uinput(self._keyboard_forwarding_ui)
        self.logger.info(
            "interceptor.py_keyboard_uinput_created",
            name=_facade().FORWARDING_DEVICE_NAME,
        )
    else:
        self.logger.info("interceptor.py_keyboard_uinput_reused")
    return self._keyboard_forwarding_ui


def _impl_HotkeyInterceptor__close_keyboard_forwarding_ui(self):
    """Destroy the process-lived keyboard uinput when run() returns."""
    ui = self._keyboard_forwarding_ui
    self._keyboard_forwarding_ui = None
    if ui is None:
        return
    try:
        ui.close()
    except OSError as error:
        self.logger.warn(
            "interceptor.py_keyboard_uinput_close_failed",
            error=str(error),
        )
    self.logger.info("interceptor.py_keyboard_uinput_closed")


def _impl_HotkeyInterceptor__ensure_pointer_forwarding_ui(self, devices: list):
    """Return the process-lived pointer uinput, creating it once.

    Args:
        devices: Grabbed pointer devices whose capabilities seed a new node.

    Returns:
        The shared ``section-wheel-interceptor`` uinput device.
    """
    if self._pointer_forwarding_ui is None:
        capabilities = (
            self._build_uinput_capabilities(devices)
            if devices
            else self._pointer_relay_capabilities()
        )
        self._pointer_forwarding_ui = _facade()._open_relay_uinput(
            capabilities,
            _facade().WHEEL_FORWARDING_DEVICE_NAME,
        )
        self._remember_own_uinput(self._pointer_forwarding_ui)
        self.logger.info(
            "interceptor.py_pointer_uinput_created",
            name=_facade().WHEEL_FORWARDING_DEVICE_NAME,
        )
    else:
        self.logger.info("interceptor.py_pointer_uinput_reused")
    return self._pointer_forwarding_ui


def _impl_HotkeyInterceptor__close_pointer_forwarding_ui(self):
    """Destroy the session-lived pointer uinput when the keyboard session ends."""
    ui = self._pointer_forwarding_ui
    self._pointer_forwarding_ui = None
    if ui is None:
        return
    try:
        ui.close()
    except OSError as error:
        self.logger.warn(
            "interceptor.py_pointer_uinput_close_failed",
            error=str(error),
        )
    self.logger.info("interceptor.py_pointer_uinput_closed")


def _impl_HotkeyInterceptor__build_uinput_capabilities(self, devices: Iterable):
    """Merge all safe capabilities across devices for the forwarding uinput.

    Args:
        devices: The grabbed devices (keyboards **and** pointers) whose
            capabilities are merged into the forwarding uinput.

    Returns:
        A uinput capabilities mapping covering every event type/code the
        grabbed devices expose, plus baseline forwarding keys. Kernel-managed
        synchronization and force-feedback types are intentionally omitted.

        Pointer device capabilities (``EV_REL`` movement/scroll axes,
        ``EV_ABS`` tablet axes, and ``BTN_*`` mouse buttons) **must** be
        carried onto the uinput verbatim: the kernel silently drops any event
        whose type/code the virtual device does not advertise, so a keyboard-
        only uinput would discard every mouse-move and click and freeze the
        pointer while the interceptor holds the devices grabbed. Keeping the
        merged pointer caps is what lets :meth:`_forward_event` relay movement
        and button events — including while a § overlay is open — instead of
        stranding them.
    """
    merged: dict[int, set[int]] = _facade().defaultdict(set)
    for dev in devices:
        for event_type, event_codes in dev.capabilities().items():
            if event_type in {_facade().ecodes.EV_SYN, _facade().ecodes.EV_FF}:
                continue
            merged[event_type].update(event_codes)
    merged[_facade().ecodes.EV_KEY].update(self._required_forward_keycodes())
    capabilities = {
        event_type: sorted(event_codes)
        for event_type, event_codes in merged.items()
        if event_codes
    }
    self.log_entry(
        "interceptor.py__build_uinput_capabilities",
        event_type_count=len(capabilities),
        keycode_count=len(capabilities.get(_facade().ecodes.EV_KEY, [])),
    )
    return capabilities


def _impl_HotkeyInterceptor__announce_devices(self, devices: list):
    """Print out the list of grabbed keyboard devices.

    Args:
        devices: The grabbed keyboard devices to announce on the console.
    """
    self.log_entry("interceptor.py__announce_devices", device_count=len(devices))
    print("Using devices:")
    for dev in devices:
        print(f"  {dev.path}: {dev.name}")


def _impl_HotkeyInterceptor__announce_bindings(self):
    """Print a short summary of configured bindings to the console."""
    bindings = self.settings.get_bindings()
    self.log_entry(
        "interceptor.py__announce_bindings",
        bindings_count=len(bindings),
    )
    if not bindings:
        print("No bindings configured.")
        return
    print("Configured bindings:")
    for binding in bindings:
        description = binding.description or binding.sequence
        target = self._binding_target(binding)
        print(f"  §{binding.sequence}: {description} -> {target}")


def _impl_HotkeyInterceptor__binding_target(self, binding):
    """Return the human-readable payload for a binding summary.

    Args:
        binding: The hotkey binding to summarize.

    Returns:
        The binding's command, script, or path — whichever is set first —
        for display in the bindings summary.
    """
    self.log_entry("interceptor.py__binding_target", sequence=binding.sequence)
    if binding.command:
        return binding.command
    if binding.script:
        return binding.script
    return binding.path


