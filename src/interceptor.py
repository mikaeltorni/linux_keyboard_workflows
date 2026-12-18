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
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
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
    credentials = struct.Struct("iII")
    try:
        payload, ancillary, flags, _ = listener.recvmsg(4096, socket.CMSG_SPACE(credentials.size))
        if not flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC):
            for level, kind, value in ancillary:
                if level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS:
                    _pid, uid, _gid = credentials.unpack(value)
                    if uid == os.getuid():
                        text = payload.decode()
                        if text.startswith("hover\n"):
                            target = json.loads(text[6:])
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
    except (OSError, ValueError, struct.error):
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
        os.environ.get("PYTEST_CURRENT_TEST")
        and getattr(UInput, "__module__", "") == "evdev.uinput"
    ):
        stub = type("StubUInput", (), {})()
        stub.device = type("Dev", (), {"path": "/dev/input/event-fake-uinput"})()
        stub.fd = -1
        stub.close = lambda: None
        stub.write = lambda *args, **kwargs: None
        stub.syn = lambda: None
        return stub  # type: ignore[return-value]
    return UInput(capabilities, name=name)


class KeyboardTopologyChangedError(RuntimeError):
    """Signals that the active evdev set must be released and rediscovered."""


class InputForwardingStalledError(KeyboardTopologyChangedError):
    """Signals that a stalled relay must exit instead of grabbing input again."""


@dataclass
class PointerCapture:
    """Owns grabbed pointer devices and the session-lived forwarding uinput."""

    devices: list
    ui: UInput | None
    # A pointer press forwarded through this temporary uinput must receive a
    # matching release before the uinput closes, even when notes mode closes
    # while the physical button is held.
    held_button_codes: set[int] = field(default_factory=set)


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
    modifier_presses: list[InputEvent] = []
    rest: list[InputEvent] = []
    for event in batch:
        if (
            event.type == ecodes.EV_KEY
            and event.value == 1
            and event.code in _MODIFIER_PRESS_CODES
        ):
            modifier_presses.append(event)
        else:
            rest.append(event)
    if not modifier_presses:
        return batch
    return modifier_presses + rest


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

    def _signal_external_edit_wakeup(self) -> None:
        """Wake the event loop so a finished VS Code edit closes on the hotkey thread."""
        try:
            os.write(self._wakeup_write, b"\0")
        except OSError as error:
            self.logger.warn(
                "interceptor.py:external_edit_wakeup",
                error=str(error),
            )

    def run(self) -> None:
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
            except NoKeyboardDevicesError:
                if not waiting_logged:
                    self.logger.warn(
                        "interceptor.py_keyboard_waiting",
                        retry_seconds=self.RECONNECT_DELAY_SECONDS,
                    )
                    waiting_logged = True
                time.sleep(self.RECONNECT_DELAY_SECONDS)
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
            except InputForwardingStalledError as error:
                self.logger.warn(
                    "interceptor.py_input_forwarding_stalled",
                    reason=str(error),
                )
            except KeyboardTopologyChangedError as error:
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

    def _run_device_session(self, keyboards: list) -> None:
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

    def _input_device_paths(self) -> set[str]:
        """Return physical keyboard-capable paths used to detect hotplug.

        Joysticks, pointer-only nodes, bootloaders, and py-evdev relay outputs
        may be recreated without a physical keyboard changing. Their lifecycle
        must not reset an active notes editor. Newly observed paths are probed
        and cached; unchanged paths require only the existing ``list_devices``
        topology check.
        """
        current_paths = set(list_devices())
        known_paths = set(self._input_path_keyboard_capability) | set(
            self._input_path_probe_retry_after
        )
        stale_paths = known_paths - current_paths
        for path in stale_paths:
            self._input_path_keyboard_capability.pop(path, None)
            self._input_path_probe_retry_after.pop(path, None)

        now = time.monotonic()
        unclassified_paths = current_paths - set(self._input_path_keyboard_capability)
        for path in sorted(unclassified_paths):
            if now < self._input_path_probe_retry_after.get(path, 0.0):
                continue
            if path in self._own_uinput_paths:
                self._input_path_keyboard_capability[path] = False
                continue
            try:
                device = InputDevice(path)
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
                    or is_own_relay_output(device)
                    or is_virtual_uinput_device(device)
                ):
                    is_keyboard = False
                elif not name and not phys:
                    # Brand-new uinput nodes can appear unnamed before udev
                    # fills name/phys. Do not treat them as a keyboard hotplug.
                    continue
                else:
                    keycodes = device.capabilities().get(ecodes.EV_KEY, [])
                    is_keyboard = has_keyboard_keycodes(keycodes)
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

    def _release_devices(self, devices: list) -> None:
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

    def _event_loop(
        self,
        devices: list,
        ui: UInput,
        watched_paths: set[str] | None = None,
    ) -> None:
        """Fan in grabbed input and report activity without blocking forwarding.

        Parameters: self - interceptor; devices - grabbed keyboards; ui - forwarding device; watched_paths - optional topology snapshot.
        Returns: None when the loop exits.
        """
        print(f"self={self} devices={devices} ui={ui} watched_paths={watched_paths}")
        runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        activity_address = "\0acc-afk-" + hashlib.sha256(os.fsencode(runtime)).hexdigest()
        try:
            activity_sender = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
        except OSError:
            activity_sender = None
        review_listener = _open_terminal_review_socket(runtime)
        self.log_entry("interceptor.py__event_loop", device_count=len(devices))
        fd_to_device = {dev.fd: dev for dev in devices}
        pointer_fds: set[int] = set()
        pointer_capture: PointerCapture | None = None
        last_progress = [time.monotonic()]
        active_capture: list[PointerCapture | None] = [None]
        stop_watchdog = threading.Event()
        stalled = threading.Event()
        watchdog: threading.Thread | None = None
        self._input_stalled = False
        media_observer = None
        if watched_paths is not None:
            media_observer = threading.Thread(target=self._watch_media_devices, args=(stop_watchdog,), name="phrase-media-observer", daemon=True)
            media_observer.start()
            watchdog = threading.Thread(
                target=self._watch_input_progress,
                args=(
                    devices,
                    ui,
                    active_capture,
                    last_progress,
                    stop_watchdog,
                    stalled,
                    threading.get_ident(),
                ),
                name="phrase-input-watchdog",
                daemon=True,
            )
            watchdog.start()
        vibe_checks = defer_public_vibe_checks.set(True)
        try:
            while True:
                if stalled.is_set():
                    raise InputForwardingStalledError("input loop exceeded stall timeout")
                pointer_capture = self._sync_pointer_capture(
                    fd_to_device=fd_to_device,
                    pointer_fds=pointer_fds,
                    capture=pointer_capture,
                    keyboard_paths={dev.path for dev in devices},
                )
                if stalled.is_set():
                    raise InputForwardingStalledError("input loop exceeded stall timeout")
                active_capture[0] = pointer_capture
                last_progress[0] = time.monotonic()
                watched_fds = list(fd_to_device) + [self._wakeup_read]
                if review_listener is not None:
                    watched_fds.insert(0, review_listener.fileno())
                try:
                    ready_fds, _, _ = select.select(
                        watched_fds,
                        [],
                        [],
                        self.RECONNECT_DELAY_SECONDS if watched_paths is not None else None,
                    )
                except OSError as error:
                    if stalled.is_set():
                        raise InputForwardingStalledError(
                            "input loop exceeded stall timeout"
                        ) from error
                    raise KeyboardTopologyChangedError(str(error)) from error
                if stalled.is_set():
                    raise InputForwardingStalledError("input loop exceeded stall timeout")
                if watched_paths is not None:
                    current_paths = self._input_device_paths()
                    if stalled.is_set():
                        raise InputForwardingStalledError("input loop exceeded stall timeout")
                    if current_paths != watched_paths:
                        self.logger.warn(
                            "interceptor.py_keyboard_topology_diff",
                            added=sorted(current_paths - watched_paths),
                            removed=sorted(watched_paths - current_paths),
                        )
                        raise KeyboardTopologyChangedError(
                            "input device topology changed"
                        )
                last_progress[0] = time.monotonic()
                if not ready_fds:
                    if watched_paths is None:
                        break
                    continue
                for fd in ready_fds:
                    if review_listener is not None and fd == review_listener.fileno():
                        for _ in range(16):
                            message = _read_terminal_review_request(review_listener)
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
                            while os.read(self._wakeup_read, 64):
                                pass
                        except BlockingIOError:
                            pass
                        self.sequence_tracker.drain_external_edit_completion()
                        self.sequence_tracker.drain_agent_monitor_refresh()
                        if self.api_command_executor is not None:
                            self.sequence_tracker.drain_api_command(ui)
                        last_progress[0] = time.monotonic()
                        continue
                    dev = fd_to_device[fd]
                    try:
                        events = dev.read()
                    except BlockingIOError:
                        continue
                    except OSError as error:
                        if stalled.is_set():
                            raise InputForwardingStalledError(
                                "input loop exceeded stall timeout"
                            ) from error
                        path = getattr(dev, "path", "unknown")
                        raise KeyboardTopologyChangedError(
                            f"{path}: {error}"
                        ) from error
                    if stalled.is_set():
                        raise InputForwardingStalledError("input loop exceeded stall timeout")
                    if not events:
                        path = getattr(dev, "path", "unknown")
                        raise KeyboardTopologyChangedError(f"{path}: device reached EOF")
                    events = list(events)
                    activity_events = [event for event in events
                                       if event.type in (ecodes.EV_KEY, ecodes.EV_REL, ecodes.EV_ABS)]
                    if activity_sender is not None and activity_events:
                        media_only = all(event.type == ecodes.EV_KEY and event.code in _AFK_MEDIA_KEYS
                                         for event in activity_events)
                        try:
                            activity_sender.sendto(f"media:{time.monotonic():.6f}".encode() if media_only else b"activity", activity_address)
                        except OSError:
                            pass
                    if fd in pointer_fds:
                        assert pointer_capture is not None and pointer_capture.ui is not None
                        for ev in events:
                            if stalled.is_set():
                                raise InputForwardingStalledError(
                                    "input loop exceeded stall timeout"
                                )
                            self._handle_captured_pointer_event(pointer_capture, ev)
                            last_progress[0] = time.monotonic()
                        continue
                    ordered = _order_keyboard_batch(events)
                    last_arrow_release = {
                        event.code: index
                        for index, event in enumerate(ordered)
                        if event.type == ecodes.EV_KEY
                        and event.value == 0
                        and event.code in BROWSE_ARROW_KEYCODES
                    }
                    for index, ev in enumerate(ordered):
                        if stalled.is_set():
                            raise InputForwardingStalledError(
                                "input loop exceeded stall timeout"
                            )
                        # evdev uses wall-clock timestamps by default. A repeat
                        # already followed by key-up in this read is obsolete
                        # even if its timestamp is recent.
                        if (
                            ev.type == ecodes.EV_KEY
                            and ev.value == 2
                            and ev.code in BROWSE_ARROW_KEYCODES
                            and (
                                index < last_arrow_release.get(ev.code, -1)
                                or 0 < ev.timestamp()
                                < time.time() - _BROWSE_REPEAT_MAX_AGE_SECONDS
                            )
                            and self.sequence_tracker.can_discard_browse_arrow_repeat(ev.code)
                            and not keyboard_passthrough_enabled()
                        ):
                            continue
                        if (ev.type == ecodes.EV_KEY and ev.code == REVIEW_RETURN_KEYCODE
                                and not keyboard_passthrough_enabled()
                                and self.sequence_tracker.handle_review_return(ev)):
                            continue
                        self._handle_keyboard_event(ui, ev)
                        last_progress[0] = time.monotonic()
        finally:
            defer_public_vibe_checks.reset(vibe_checks)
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

    def _watch_media_devices(self, stop: threading.Event) -> None:
        """Observe media-capable devices without grabbing or modifying their events.

        Parameters: self - interceptor; stop - signal ending the observer.
        Returns: None when the observer stops.
        """
        print(f"self={self} stop={stop}")
        runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        address = "\0acc-afk-" + hashlib.sha256(os.fsencode(runtime)).hexdigest()
        devices = {}
        sender = None
        try:
            sender = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
            next_scan = 0.0
            while not stop.is_set():
                now = time.monotonic()
                if now >= next_scan:
                    paths = set(list_devices())
                    for path in set(devices) - paths:
                        devices.pop(path).close()
                    for path in paths - set(devices):
                        device = None
                        try:
                            device = InputDevice(path)
                            keys = device.capabilities().get(ecodes.EV_KEY, [])
                            if not is_virtual_uinput_device(device) and not is_own_relay_output(device) and _AFK_MEDIA_KEYS.intersection(keys):
                                devices[path] = device
                                device = None
                        except OSError:
                            pass
                        finally:
                            if device is not None:
                                device.close()
                    next_scan = now + 2
                try:
                    ready, _, _ = media_select(list(devices.values()), [], [], 0.25)
                    for device in ready:
                        if any(event.type == ecodes.EV_KEY and event.code in _AFK_MEDIA_KEYS for event in device.read()):
                            try:
                                sender.sendto(f"media:{time.monotonic():.6f}".encode(), address)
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

    def _watch_input_progress(
        self,
        keyboards: list,
        ui: UInput,
        active_capture: list[PointerCapture | None],
        last_progress: list[float],
        stop: threading.Event,
        stalled: threading.Event,
        input_thread_id: int,
    ) -> None:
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
            elapsed = time.monotonic() - last_progress[0]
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
            frame = sys._current_frames().get(input_thread_id)
            stack = (
                [
                    f"{os.path.basename(item.filename)}:{item.name}"
                    for item in traceback.extract_stack(frame)[-20:]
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

    def _handle_keyboard_event(self, ui: UInput, event: InputEvent) -> None:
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
            raise InputForwardingStalledError("input loop exceeded stall timeout")
        if passthrough:
            self._forward_event(ui, event)
            return
        decision = self.sequence_tracker.handle_event(event)
        if self._input_stalled:
            raise InputForwardingStalledError("input loop exceeded stall timeout")
        if decision.forward_event:
            self._forward_event(ui, event)
            return
        if decision.flush_keycodes:
            self.keystroke_emitter.emit_keycodes(ui, decision.flush_keycodes)
            return
        if decision.binding:
            self._execute_binding(decision, ui)

    def _handle_captured_pointer_event(
        self, capture: PointerCapture, event: InputEvent
    ) -> None:
        """Forward pointer activity while routing only vertical wheel steps.

        Args:
            capture: Active pointer grab and its temporary forwarding uinput.
            event: Event read from a pointer grabbed for an active § menu.
        """
        assert capture.ui is not None
        if event.type == ecodes.EV_SYN:
            # evdev supplies one SYN_REPORT at the end of each physical mouse
            # packet. Preserve that boundary instead of flushing uinput after
            # every individual X/Y/button event; per-event flushes amplify
            # Python scheduling jitter into visible pointer stalls.
            if event.code == ecodes.SYN_REPORT:
                capture.ui.syn()
            return
        if event.type == ecodes.EV_REL and event.code == ecodes.REL_WHEEL:
            self._handle_keyboard_event(capture.ui, event)
            return
        # High-resolution wheel deltas accompany REL_WHEEL on modern mice. The
        # matching REL_WHEEL step drives the menu, so suppress its companion to
        # keep the focused application from scrolling underneath the overlay.
        if event.type == ecodes.EV_REL and event.code == ecodes.REL_WHEEL_HI_RES:
            return
        self._forward_captured_pointer_event(capture, event)

    def _forward_captured_pointer_event(
        self, capture: PointerCapture, event: InputEvent
    ) -> None:
        """Relay one non-wheel pointer event and remember pressed buttons.

        Args:
            capture: Active pointer grab and its temporary forwarding uinput.
            event: Movement, button, or other non-wheel input to relay.
        """
        assert capture.ui is not None
        if event.type == ecodes.EV_KEY:
            if event.value == 1:
                capture.held_button_codes.add(event.code)
            elif event.value == 0:
                capture.held_button_codes.discard(event.code)
        capture.ui.write(event.type, event.code, event.value)

    def _wheel_capture_active(self) -> bool:
        """Return whether the tracker currently owns vertical wheel navigation."""
        return getattr(self.sequence_tracker, "wheel_capture_active", False) is True

    def _sync_pointer_capture(
        self,
        fd_to_device: dict[int, object],
        pointer_fds: set[int],
        capture: PointerCapture | None,
        keyboard_paths: set[str],
    ) -> PointerCapture | None:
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

    def _request_pointer_capture(self, keyboard_paths: set[str]) -> None:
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
        worker = threading.Thread(
            target=self._capture_pointers_in_background,
            args=(generation, keyboard_paths),
            name="phrase-pointer-capture",
            daemon=True,
        )
        worker.start()

    def _request_pointer_path_discovery(self, keyboard_paths: set[str]) -> None:
        """Discover wheel paths once in the background without grabbing them."""
        if self.pointer_finder is None:
            return
        with self._pointer_path_discovery_lock:
            if self._pointer_path_discovery_started or self._known_pointer_paths is not None:
                return
            self._pointer_path_discovery_started = True
        threading.Thread(
            target=self._discover_pointer_paths_in_background,
            args=(keyboard_paths,),
            name="phrase-pointer-discovery",
            daemon=True,
        ).start()

    def _discover_pointer_paths_in_background(self, keyboard_paths: set[str]) -> None:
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

    def _capture_pointers_in_background(
        self,
        generation: int,
        keyboard_paths: set[str],
    ) -> None:
        """Grab wheel devices and build their relay outside the hotkey thread."""
        capture: PointerCapture | None = None
        devices: list = []
        retry_armed = False
        try:
            devices = self._grab_pointer_devices_with_retry(generation, keyboard_paths)
            if devices:
                capture = PointerCapture(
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

    def _grab_pointer_devices_with_retry(
        self,
        generation: int,
        keyboard_paths: set[str],
    ) -> list:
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
        deadline = time.monotonic() + self.POINTER_CAPTURE_RETRY_SECONDS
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
            if time.monotonic() >= deadline:
                self.logger.warn(
                    "interceptor.py_pointer_capture_grab_deadline",
                    attempts=attempt,
                )
                return []
            if not self._pointer_capture_request_current(generation):
                return []
            time.sleep(self.POINTER_CAPTURE_RETRY_INTERVAL_SECONDS)

    def _pointer_capture_request_current(self, generation: int) -> bool:
        """Return whether a capture worker's request is still wanted."""
        with self._pointer_capture_lock:
            return (
                self._pointer_capture_requested
                and generation == self._pointer_capture_generation
            )

    def _take_pending_pointer_capture(self) -> PointerCapture | None:
        """Return a worker-created pointer capture for attachment on this thread."""
        with self._pointer_capture_lock:
            capture = self._pending_pointer_capture
            self._pending_pointer_capture = None
            return capture

    def _cancel_pointer_capture_request(self) -> None:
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

    def _detach_pointer_capture(
        self,
        capture: PointerCapture | None,
        fd_to_device: dict[int, object],
        pointer_fds: set[int],
    ) -> None:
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

    def _release_pointer_capture_async(self, capture: PointerCapture) -> None:
        """Release temporary pointer grabs without blocking the hotkey thread."""
        threading.Thread(
            target=self._release_pointer_capture,
            args=(capture,),
            name="phrase-pointer-release",
            daemon=True,
        ).start()

    def _remember_own_uinput(self, ui: UInput) -> None:
        """Record a relay node so topology monitoring never treats it as a keyboard."""
        device = getattr(ui, "device", None)
        path = getattr(device, "path", None)
        if path:
            self._own_uinput_paths.add(path)
            self._input_path_keyboard_capability[path] = False

    def _ensure_keyboard_forwarding_ui(self, keyboards: list) -> UInput:
        """Return the process-lived keyboard uinput, creating it once.

        Args:
            keyboards: Grabbed keyboard devices whose capabilities seed a new node.

        Returns:
            The shared ``section-interceptor`` uinput device.
        """
        if self._keyboard_forwarding_ui is None:
            self._keyboard_forwarding_ui = _open_relay_uinput(
                self._build_uinput_capabilities(keyboards),
                FORWARDING_DEVICE_NAME,
            )
            self._remember_own_uinput(self._keyboard_forwarding_ui)
            self.logger.info(
                "interceptor.py_keyboard_uinput_created",
                name=FORWARDING_DEVICE_NAME,
            )
        else:
            self.logger.info("interceptor.py_keyboard_uinput_reused")
        return self._keyboard_forwarding_ui

    def _close_keyboard_forwarding_ui(self) -> None:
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

    def _ensure_pointer_forwarding_ui(self, devices: list) -> UInput:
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
            self._pointer_forwarding_ui = _open_relay_uinput(
                capabilities,
                WHEEL_FORWARDING_DEVICE_NAME,
            )
            self._remember_own_uinput(self._pointer_forwarding_ui)
            self.logger.info(
                "interceptor.py_pointer_uinput_created",
                name=WHEEL_FORWARDING_DEVICE_NAME,
            )
        else:
            self.logger.info("interceptor.py_pointer_uinput_reused")
        return self._pointer_forwarding_ui

    def _close_pointer_forwarding_ui(self) -> None:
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

    def _release_pointer_capture(self, capture: PointerCapture) -> None:
        """Ungrab pointer devices without destroying the session uinput node."""
        self._release_pointer_buttons(capture)
        self._release_pointer_devices(capture.devices)

    def _release_pointer_buttons(self, capture: PointerCapture) -> None:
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
                capture.ui.write(ecodes.EV_KEY, code, 0)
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
    def _release_pointer_devices(self, devices: list) -> None:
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

    def _register_caps_lock_reader(self, devices: list) -> None:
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
                    if ecodes.LED_CAPSL in dev.leds():
                        return True
                except OSError:
                    continue
            return False

        self.keystroke_emitter.set_caps_lock_reader(caps_lock_active)

    def _pointer_relay_capabilities(self) -> dict:
        """Return a static wheel/pointer cap set for the process-lived relay.

        Used at session start before any physical mouse is grabbed so the
        virtual node exists before the first notes menu.
        """
        keys = [
            ecodes.BTN_LEFT,
            ecodes.BTN_RIGHT,
            ecodes.BTN_MIDDLE,
            ecodes.BTN_SIDE,
            ecodes.BTN_EXTRA,
        ]
        rel = [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL, ecodes.REL_HWHEEL]
        for name in ("REL_WHEEL_HI_RES", "REL_HWHEEL_HI_RES"):
            code = getattr(ecodes, name, None)
            if code is not None:
                rel.append(code)
        return {ecodes.EV_KEY: keys, ecodes.EV_REL: rel}

    def _build_uinput_capabilities(self, devices: Iterable) -> dict:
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
        merged: dict[int, set[int]] = defaultdict(set)
        for dev in devices:
            for event_type, event_codes in dev.capabilities().items():
                if event_type in {ecodes.EV_SYN, ecodes.EV_FF}:
                    continue
                merged[event_type].update(event_codes)
        merged[ecodes.EV_KEY].update(self._required_forward_keycodes())
        capabilities = {
            event_type: sorted(event_codes)
            for event_type, event_codes in merged.items()
            if event_codes
        }
        self.log_entry(
            "interceptor.py__build_uinput_capabilities",
            event_type_count=len(capabilities),
            keycode_count=len(capabilities.get(ecodes.EV_KEY, [])),
        )
        return capabilities

    def _required_forward_keycodes(self) -> set[int]:
        """Return baseline keys that must always be available on the uinput device."""
        self.log_entry("interceptor.py__required_forward_keycodes")
        return {
            ecodes.KEY_BACKSPACE,
            ecodes.KEY_DELETE,
            ecodes.KEY_SPACE,
            ecodes.KEY_ENTER,
            ecodes.KEY_KPENTER,
            ecodes.KEY_LEFTSHIFT,
            ecodes.KEY_RIGHTSHIFT,
        }

    def _resolve_section_codes_for_devices(self, devices: list) -> list[int]:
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

    def _announce_devices(self, devices: list) -> None:
        """Print out the list of grabbed keyboard devices.

        Args:
            devices: The grabbed keyboard devices to announce on the console.
        """
        self.log_entry("interceptor.py__announce_devices", device_count=len(devices))
        print("Using devices:")
        for dev in devices:
            print(f"  {dev.path}: {dev.name}")

    def _announce_bindings(self) -> None:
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

    def _binding_target(self, binding) -> str | None:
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

    def _forward_event(self, ui: UInput, event: InputEvent) -> None:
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
        if event.type == ecodes.EV_KEY:
            self._forward_key_event(ui, event)
            return
        # Non-EV_KEY events (e.g., EV_ABS) are forwarded directly
        ui.write(event.type, event.code, event.value)
        ui.syn()

    def _forward_key_event(self, ui: UInput, event: InputEvent) -> None:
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
        ui.write(ecodes.EV_KEY, code, value)
        ui.syn()

    def _release_held_keys(self, ui: UInput) -> None:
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
                ui.write(ecodes.EV_KEY, code, 0)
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

    def _execute_binding(self, decision: SequenceDecision, ui: UInput) -> None:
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
