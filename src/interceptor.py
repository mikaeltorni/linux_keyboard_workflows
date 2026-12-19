"""Keyboard event interceptor with automatic evdev device reconnection."""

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

from .interceptor_InputForwardingStalledError import InputForwardingStalledError
from .interceptor_KeyboardTopologyChangedError import KeyboardTopologyChangedError
from .interceptor_PointerCapture import PointerCapture
from .interceptor_announce import _impl_HotkeyInterceptor__announce_bindings, _impl_HotkeyInterceptor__announce_devices, _impl_HotkeyInterceptor__binding_target, _impl_HotkeyInterceptor__build_uinput_capabilities, _impl_HotkeyInterceptor__cancel_pointer_capture_request, _impl_HotkeyInterceptor__capture_pointers_in_background, _impl_HotkeyInterceptor__close_keyboard_forwarding_ui, _impl_HotkeyInterceptor__close_pointer_forwarding_ui, _impl_HotkeyInterceptor__detach_pointer_capture, _impl_HotkeyInterceptor__discover_pointer_paths_in_background, _impl_HotkeyInterceptor__ensure_keyboard_forwarding_ui, _impl_HotkeyInterceptor__ensure_pointer_forwarding_ui, _impl_HotkeyInterceptor__event_loop
from .interceptor_constants import _AFK_MEDIA_KEYS, _BROWSE_REPEAT_MAX_AGE_SECONDS, _MODIFIER_PRESS_CODES
from .interceptor_execute import _impl_HotkeyInterceptor__execute_binding, _impl_HotkeyInterceptor__forward_captured_pointer_event, _impl_HotkeyInterceptor__forward_event, _impl_HotkeyInterceptor__forward_key_event, _impl_HotkeyInterceptor__grab_pointer_devices_with_retry, _impl_HotkeyInterceptor__handle_captured_pointer_event, _impl_HotkeyInterceptor__handle_keyboard_event, _impl_HotkeyInterceptor__input_device_paths, _impl_HotkeyInterceptor__pointer_capture_request_current, _impl_HotkeyInterceptor__pointer_relay_capabilities, _impl_HotkeyInterceptor__register_caps_lock_reader, _impl_HotkeyInterceptor__release_devices, _impl_HotkeyInterceptor__release_held_keys, _impl_HotkeyInterceptor__release_pointer_buttons, _impl_HotkeyInterceptor__release_pointer_capture, _impl_HotkeyInterceptor__release_pointer_capture_async, _impl_HotkeyInterceptor__release_pointer_devices
from .interceptor_open import _open_relay_uinput, _open_terminal_review_socket, _order_keyboard_batch, _read_terminal_review_request
from .interceptor_remember import _impl_HotkeyInterceptor__remember_own_uinput, _impl_HotkeyInterceptor__request_pointer_capture, _impl_HotkeyInterceptor__request_pointer_path_discovery, _impl_HotkeyInterceptor__required_forward_keycodes, _impl_HotkeyInterceptor__resolve_section_codes_for_devices, _impl_HotkeyInterceptor__run_device_session, _impl_HotkeyInterceptor__signal_external_edit_wakeup, _impl_HotkeyInterceptor__sync_pointer_capture, _impl_HotkeyInterceptor__take_pending_pointer_capture, _impl_HotkeyInterceptor__watch_input_progress, _impl_HotkeyInterceptor__watch_media_devices, _impl_HotkeyInterceptor__wheel_capture_active, _impl_HotkeyInterceptor_run



class HotkeyInterceptor(BaseComponent):
    """Grabs keyboard events, intercepts the configured hotkey, and forwards the rest."""
    RECONNECT_DELAY_SECONDS = 0.1

    INPUT_TOPOLOGY_PROBE_RETRY_SECONDS = 1.0

    INPUT_STALL_TIMEOUT_SECONDS = 5.0

    INPUT_STALL_CHECK_SECONDS = 0.25

    # A reopened § menu can race the asynchronous release of the previous
    # capture: grabbing a device that the release worker still holds fails
    # with EBUSY. The capture worker retries within this window so the wheel
    # reliably drives the menu instead of staying dead for the whole session.
    POINTER_CAPTURE_RETRY_SECONDS = 2.0

    POINTER_CAPTURE_RETRY_INTERVAL_SECONDS = 0.05

    def __init__(
        self,
        keyboard_finder: KeyboardFinder,
        hotkey_handler: HotkeyHandler,
        settings: HotkeySettings,
        keystroke_emitter: KeystrokeEmitter,
        sequence_tracker: HotkeySequenceTracker,
        section_keycode_resolver: SectionKeycodeResolver,
        translator: KeyTranslator,
        pointer_finder: PointerFinder | None = None,
        logger=None,
    ):
        """
        Initialize the interceptor with its collaborators.

        Args:
            keyboard_finder: Component responsible for selecting the input device.
            hotkey_handler: Component that reacts to the configured hotkey.
            settings: Hotkey configuration for interception.
            keystroke_emitter: Component capable of replaying suppressed keystrokes.
            sequence_tracker: Tracks captured hotkey sequences to match bindings.
            section_keycode_resolver: Resolves which section keycodes the device supports.
            translator: Keyboard layout-aware translator used for character lookups.
            pointer_finder: Optional finder that grabs wheel-capable pointer
                devices so scroll events reach the router.
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.keyboard_finder = keyboard_finder
        self.pointer_finder = pointer_finder
        self.hotkey_handler = hotkey_handler
        self.settings = settings
        self.keystroke_emitter = keystroke_emitter
        self.sequence_tracker = sequence_tracker
        self.api_command_executor = None
        self.section_keycode_resolver = section_keycode_resolver
        self.translator = translator
        self.section_keycodes = settings.get_section_keycodes()
        self._configured_section_keycodes = list(self.section_keycodes)
        # Keycodes whose press was forwarded to the current uinput device and
        # not yet balanced by a release. The OS treats these as physically held
        # (and autorepeats them), so they MUST be released before the uinput is
        # torn down — otherwise a session that ends mid-keypress (device
        # hotplug, or the physical release being lost on unplug) leaves the key
        # stuck down and repeating until the service restarts.
        self._held_keycodes: set[int] = set()
        # Cache whether each observed event node is a physical, keyboard-capable
        # device. The event loop checks topology frequently, so probing only new
        # paths keeps capability I/O out of normal input forwarding. Failed
        # probes are retried on a cooldown so a keyboard appearing during a
        # transient hotplug race is not permanently ignored.
        self._input_path_keyboard_capability: dict[str, bool] = {}
        self._input_path_probe_retry_after: dict[str, float] = {}
        self._pointer_capture_lock = threading.Lock()
        self._pointer_capture_generation = 0
        self._pointer_capture_requested = False
        self._pointer_capture_starting = False
        self._pointer_capture_attempted = False
        self._pending_pointer_capture: PointerCapture | None = None
        # Process-lived relays. Creating/destroying these uinput nodes is a
        # udev add/remove; on NVIDIA X11 that starts mutter's RandR
        # hardware-probe loop (~16 Hz) and drops mouse events. Keyboard
        # topology reconnects must reuse both nodes. Grab/ungrab physical
        # devices per session; keep the virtual nodes until run() returns.
        self._pointer_forwarding_ui: UInput | None = None
        self._keyboard_forwarding_ui: UInput | None = None
        self._own_uinput_paths: set[str] = set()
        self._pointer_path_discovery_lock = threading.Lock()
        self._pointer_path_discovery_started = False
        self._known_pointer_paths: list[str] | None = None
        self._input_stalled = False
        self._wakeup_read, self._wakeup_write = os.pipe()
        flags = fcntl.fcntl(self._wakeup_read, fcntl.F_GETFL)
        fcntl.fcntl(self._wakeup_read, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self.log_entry(
            "interceptor.py_HotkeyInterceptor.__init__",
            keyboard_finder=keyboard_finder,
            hotkey_handler=hotkey_handler,
            settings=settings,
            section_keycodes=self.section_keycodes,
            keystroke_emitter=keystroke_emitter,
            sequence_tracker=sequence_tracker,
            section_keycode_resolver=section_keycode_resolver,
            translator=translator,
        )

    def _signal_external_edit_wakeup(self):
        return _impl_HotkeyInterceptor__signal_external_edit_wakeup(self)
    def run(self):
        return _impl_HotkeyInterceptor_run(self)
    def _run_device_session(self, keyboards: list):
        return _impl_HotkeyInterceptor__run_device_session(self, keyboards)
    def _input_device_paths(self):
        return _impl_HotkeyInterceptor__input_device_paths(self)
    def _release_devices(self, devices: list):
        return _impl_HotkeyInterceptor__release_devices(self, devices)
    def _event_loop(self, devices: list, ui: UInput, watched_paths: set[str] | None=None):
        return _impl_HotkeyInterceptor__event_loop(self, devices, ui, watched_paths)
    def _watch_media_devices(self, stop: threading.Event):
        return _impl_HotkeyInterceptor__watch_media_devices(self, stop)
    def _watch_input_progress(self, keyboards: list, ui: UInput, active_capture: list[PointerCapture | None], last_progress: list[float], stop: threading.Event, stalled: threading.Event, input_thread_id: int):
        return _impl_HotkeyInterceptor__watch_input_progress(self, keyboards, ui, active_capture, last_progress, stop, stalled, input_thread_id)
    def _handle_keyboard_event(self, ui: UInput, event: InputEvent):
        return _impl_HotkeyInterceptor__handle_keyboard_event(self, ui, event)
    def _handle_captured_pointer_event(self, capture: PointerCapture, event: InputEvent):
        return _impl_HotkeyInterceptor__handle_captured_pointer_event(self, capture, event)
    def _forward_captured_pointer_event(self, capture: PointerCapture, event: InputEvent):
        return _impl_HotkeyInterceptor__forward_captured_pointer_event(self, capture, event)
    def _wheel_capture_active(self):
        return _impl_HotkeyInterceptor__wheel_capture_active(self)
    def _sync_pointer_capture(self, fd_to_device: dict[int, object], pointer_fds: set[int], capture: PointerCapture | None, keyboard_paths: set[str]):
        return _impl_HotkeyInterceptor__sync_pointer_capture(self, fd_to_device, pointer_fds, capture, keyboard_paths)
    def _request_pointer_capture(self, keyboard_paths: set[str]):
        return _impl_HotkeyInterceptor__request_pointer_capture(self, keyboard_paths)
    def _request_pointer_path_discovery(self, keyboard_paths: set[str]):
        return _impl_HotkeyInterceptor__request_pointer_path_discovery(self, keyboard_paths)
    def _discover_pointer_paths_in_background(self, keyboard_paths: set[str]):
        return _impl_HotkeyInterceptor__discover_pointer_paths_in_background(self, keyboard_paths)
    def _capture_pointers_in_background(self, generation: int, keyboard_paths: set[str]):
        return _impl_HotkeyInterceptor__capture_pointers_in_background(self, generation, keyboard_paths)
    def _grab_pointer_devices_with_retry(self, generation: int, keyboard_paths: set[str]):
        return _impl_HotkeyInterceptor__grab_pointer_devices_with_retry(self, generation, keyboard_paths)
    def _pointer_capture_request_current(self, generation: int):
        return _impl_HotkeyInterceptor__pointer_capture_request_current(self, generation)
    def _take_pending_pointer_capture(self):
        return _impl_HotkeyInterceptor__take_pending_pointer_capture(self)
    def _cancel_pointer_capture_request(self):
        return _impl_HotkeyInterceptor__cancel_pointer_capture_request(self)
    def _detach_pointer_capture(self, capture: PointerCapture | None, fd_to_device: dict[int, object], pointer_fds: set[int]):
        return _impl_HotkeyInterceptor__detach_pointer_capture(self, capture, fd_to_device, pointer_fds)
    def _release_pointer_capture_async(self, capture: PointerCapture):
        return _impl_HotkeyInterceptor__release_pointer_capture_async(self, capture)
    def _remember_own_uinput(self, ui: UInput):
        return _impl_HotkeyInterceptor__remember_own_uinput(self, ui)
    def _ensure_keyboard_forwarding_ui(self, keyboards: list):
        return _impl_HotkeyInterceptor__ensure_keyboard_forwarding_ui(self, keyboards)
    def _close_keyboard_forwarding_ui(self):
        return _impl_HotkeyInterceptor__close_keyboard_forwarding_ui(self)
    def _ensure_pointer_forwarding_ui(self, devices: list):
        return _impl_HotkeyInterceptor__ensure_pointer_forwarding_ui(self, devices)
    def _close_pointer_forwarding_ui(self):
        return _impl_HotkeyInterceptor__close_pointer_forwarding_ui(self)
    def _release_pointer_capture(self, capture: PointerCapture):
        return _impl_HotkeyInterceptor__release_pointer_capture(self, capture)
    def _release_pointer_buttons(self, capture: PointerCapture):
        return _impl_HotkeyInterceptor__release_pointer_buttons(self, capture)
    def _release_pointer_devices(self, devices: list):
        return _impl_HotkeyInterceptor__release_pointer_devices(self, devices)
    def _register_caps_lock_reader(self, devices: list):
        return _impl_HotkeyInterceptor__register_caps_lock_reader(self, devices)
    def _pointer_relay_capabilities(self):
        return _impl_HotkeyInterceptor__pointer_relay_capabilities(self)
    def _build_uinput_capabilities(self, devices: Iterable):
        return _impl_HotkeyInterceptor__build_uinput_capabilities(self, devices)
    def _required_forward_keycodes(self):
        return _impl_HotkeyInterceptor__required_forward_keycodes(self)
    def _resolve_section_codes_for_devices(self, devices: list):
        return _impl_HotkeyInterceptor__resolve_section_codes_for_devices(self, devices)
    def _announce_devices(self, devices: list):
        return _impl_HotkeyInterceptor__announce_devices(self, devices)
    def _announce_bindings(self):
        return _impl_HotkeyInterceptor__announce_bindings(self)
    def _binding_target(self, binding):
        return _impl_HotkeyInterceptor__binding_target(self, binding)
    def _forward_event(self, ui: UInput, event: InputEvent):
        return _impl_HotkeyInterceptor__forward_event(self, ui, event)
    def _forward_key_event(self, ui: UInput, event: InputEvent):
        return _impl_HotkeyInterceptor__forward_key_event(self, ui, event)
    def _release_held_keys(self, ui: UInput):
        return _impl_HotkeyInterceptor__release_held_keys(self, ui)
    def _execute_binding(self, decision: SequenceDecision, ui: UInput):
        return _impl_HotkeyInterceptor__execute_binding(self, decision, ui)
