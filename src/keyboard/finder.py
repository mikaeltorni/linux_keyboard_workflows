"""Discovery logic for selecting the most suitable keyboard device."""

import sys
import time
from collections.abc import Collection
from dataclasses import dataclass

from evdev import InputDevice, list_devices, ecodes

from ..base_component import BaseComponent
from ..service_console import show_message
from .scorer import DeviceScorer

FORWARDING_DEVICE_NAME = "section-interceptor"
WHEEL_FORWARDING_DEVICE_NAME = "section-wheel-interceptor"
UINPUT_PHYS_PREFIX = "py-evdev-uinput"

# uinput nodes created by this program. Grabbing one of these would feed our
# own forwarded events back into the interceptor and echo them forever.
OWN_VIRTUAL_DEVICE_NAMES = frozenset(
    {FORWARDING_DEVICE_NAME, WHEEL_FORWARDING_DEVICE_NAME}
)


def has_keyboard_keycodes(keycodes: Collection[int]) -> bool:
    """Return whether EV_KEY codes contain normal alphabetic keyboard keys.

    Args:
        keycodes: EV_KEY codes reported by an input device.

    The topology monitor and keyboard discovery must use the same capability
    boundary. Otherwise a joystick or pointer can be treated as a keyboard
    hotplug even though discovery would never select it for interception.
    """
    return ecodes.KEY_A in keycodes or ecodes.KEY_Q in keycodes


def is_own_relay_output(device: InputDevice) -> bool:
    """Return whether ``device`` is a uinput node created by this program.

    Args:
        device: Open evdev device being considered for §-scoped wheel capture.

    Unlike :func:`is_virtual_uinput_device`, this deliberately does NOT treat
    every py-evdev uinput node as off-limits. A *foreign* relay's output (for
    example a window-tiler script that exclusively grabbed the physical mouse)
    is the only node still carrying that mouse's wheel events, so the §-scoped
    pointer capture must be allowed to grab it — otherwise the desktop keeps
    scrolling behind the menu. Only our own outputs create a feedback loop and
    must stay excluded.
    """
    return getattr(device, "name", None) in OWN_VIRTUAL_DEVICE_NAMES


def is_virtual_uinput_device(device: InputDevice) -> bool:
    """Return whether ``device`` is any py-evdev virtual input node.

    Args:
        device: Open evdev device being considered for exclusive interception.

    A relay must never grab another relay's output: doing so can create a
    feedback path and lets an unrelated virtual-device restart interrupt the
    physical keyboard forwarding session.
    """
    phys = getattr(device, "phys", None)
    return (
        getattr(device, "name", None) == FORWARDING_DEVICE_NAME
        or (isinstance(phys, str) and phys.startswith(UINPUT_PHYS_PREFIX))
    )


class NoKeyboardDevicesError(RuntimeError):
    """Raised when no readable keyboard is currently available."""


@dataclass(frozen=True)
class KeyboardCandidate:
    """Pairs a detected input device with its key capabilities."""

    device: InputDevice
    keycodes: list[int]


@dataclass(frozen=True)
class RankedKeyboard:
    """Wraps a candidate device alongside its score."""

    score: int
    device: InputDevice
    keycodes: list[int]


class KeyboardFinder(BaseComponent):
    """Locates and grabs physical keyboard-like input devices only."""

    def __init__(self, scorer: DeviceScorer, logger=None):
        """
        Initialize the keyboard finder with a scorer and logger.

        Args:
            scorer: Device scoring utility.
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.scorer = scorer
        self.log_entry(
            "keyboard_finder.py_KeyboardFinder.__init__",
            scorer=scorer,
        )

    def find_keyboards(self, preferred_keycodes: list[int] | None = None) -> list[InputDevice]:
        """
        Detect and return all available keyboard-like input devices.

        Args:
            preferred_keycodes: Optional key codes the device should support
                (e.g., section/backtick key codes). If provided, preferred devices
                will be ordered first in the returned list.
        """
        self.log_entry(
            "keyboard_finder.py_find_keyboards",
            preferred_keycodes=preferred_keycodes,
        )
        candidates = self._discover_candidates()
        ranked = self._rank_candidates(candidates)
        ranked_with_preference = self._filter_by_preference(ranked, preferred_keycodes)
        selection_pool = self._select_all_devices(ranked_with_preference)

        self.log_entry(
            "keyboard_finder.py_find_keyboard_candidates",
            candidate_count=len(ranked),
            preferred_candidate_count=len(selection_pool),
        )

        self._print_candidates(ranked)
        self._grab_devices(selection_pool)

        selected_devices = [entry.device for entry in selection_pool]
        self.log_entry(
            "keyboard_finder.py_find_keyboard_selected",
            selected_devices=[dev.path for dev in selected_devices],
        )
        return selected_devices

    def _discover_candidates(self) -> list[KeyboardCandidate]:
        """Find physical keyboards, using pointer hybrids only as a fallback.
        Parameters: self - keyboard finder.
        Returns: open keyboard candidates.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        self.log_entry("keyboard_finder.py__discover_candidates")
        candidates: list[KeyboardCandidate] = []
        pointer_hybrids: list[KeyboardCandidate] = []
        for path in sorted(list_devices()):
            device = self._open_device(path)
            if not device:
                continue
            try:
                keycodes = self._get_device_keycodes(device)
            except OSError as error:
                self.logger.warn(
                    "keyboard_finder.py_capability_probe_failed",
                    path=path,
                    error=str(error),
                )
                self._close_device(device)
                continue
            if is_own_relay_output(device) or is_virtual_uinput_device(device):
                self.log_entry(
                    "keyboard_finder.py_ignore_virtual_uinput_device",
                    path=device.path,
                    name=device.name,
                    phys=device.phys,
                )
                self._close_device(device)
                continue
            if self._is_keyboard_caps(keycodes):
                candidate = KeyboardCandidate(device=device, keycodes=keycodes)
                if self._has_pointer_motion(device):
                    pointer_hybrids.append(candidate)
                else:
                    candidates.append(candidate)
            else:
                self._close_device(device)
        if candidates:
            for candidate in pointer_hybrids:
                self.logger.info(
                    "keyboard_finder.py_pointer_hybrid_skipped",
                    path=getattr(candidate.device, "path", "unknown"),
                    name=getattr(candidate.device, "name", "unknown"),
                )
                self._close_device(candidate.device)
        elif pointer_hybrids:
            candidates = pointer_hybrids
            self.logger.warn(
                "keyboard_finder.py_pointer_hybrid_fallback",
                devices=[
                    getattr(candidate.device, "path", "unknown")
                    for candidate in pointer_hybrids
                ],
            )
        if not candidates:
            raise NoKeyboardDevicesError(
                "No keyboard-like input devices found. "
                "Ensure you have permission to read /dev/input (root/input group) "
                "and that a keyboard is connected."
            )
        result = candidates
        print(f"result=<{len(result)} devices>", file=sys.stderr)
        return result

    def _has_pointer_motion(self, device: InputDevice) -> bool:
        """Return whether a keyboard-like node also carries pointer movement.

        Args:
            device: Open evdev device whose relative-axis capabilities are
                inspected.

        ``REL_X`` and ``REL_Y`` together distinguish a pointer-first hybrid from
        keyboard consumer-control nodes that may expose only ``REL_DIAL`` or a
        wheel-like auxiliary axis.
        """
        rel_codes = set(device.capabilities().get(ecodes.EV_REL, []))
        return {ecodes.REL_X, ecodes.REL_Y}.issubset(rel_codes)

    def _open_device(self, path: str) -> InputDevice | None:
        """Open an input device path, returning None if it cannot be accessed.

        Args:
            path: Filesystem path to the evdev input device (e.g. ``/dev/input/event3``).

        Returns:
            The opened :class:`InputDevice`, or ``None`` when it cannot be accessed.
        """
        self.log_entry(
            "keyboard_finder.py__open_device",
            path=path,
        )
        try:
            return InputDevice(path)
        except OSError:
            return None

    def _get_device_keycodes(self, device: InputDevice) -> list[int]:
        """Return the list of EV_KEY codes supported by the device.

        Args:
            device: The evdev input device to inspect.

        Returns:
            The list of EV_KEY codes the device reports as supported.
        """
        self.log_entry(
            "keyboard_finder.py__get_device_keycodes",
            device=device,
        )
        caps = device.capabilities().get(ecodes.EV_KEY, [])
        return list(caps)

    def _is_keyboard_caps(self, keycodes: list[int]) -> bool:
        """Return True when keycodes resemble a keyboard layout.

        Args:
            keycodes: The EV_KEY codes reported by a candidate device.

        Returns:
            ``True`` when the codes include alphabetic keys typical of a keyboard.
        """
        self.log_entry(
            "keyboard_finder.py__is_keyboard_caps",
            keycodes_count=len(keycodes),
        )
        return has_keyboard_keycodes(keycodes)

    def _rank_candidates(self, candidates: list[KeyboardCandidate]) -> list[RankedKeyboard]:
        """Order keyboards by descending score.
        Parameters: self - keyboard finder; candidates - open keyboards.
        Returns: ranked keyboards.
        """
        print(f"self={object.__repr__(self)} candidates=<{len(candidates)} devices>", file=sys.stderr)
        self.log_entry(
            "keyboard_finder.py__rank_candidates",
            candidates_count=len(candidates),
        )
        ranked = [
            RankedKeyboard(
                score=self.scorer.score(candidate.device, candidate.keycodes),
                device=candidate.device,
                keycodes=candidate.keycodes,
            )
            for candidate in candidates
        ]
        result = sorted(ranked, key=lambda item: item.score, reverse=True)
        print(f"result=<{len(result)} devices>", file=sys.stderr)
        return result

    def _print_candidates(self, ranked: list[RankedKeyboard]) -> None:
        """Print ranked keyboard candidates to the console.

        Args:
            ranked: The ranked keyboard candidates to display, best first.
        """
        self.log_entry(
            "keyboard_finder.py__print_candidates",
            candidate_count=len(ranked),
        )
        show_message("Keyboard candidates (best first):")
        for entry in ranked:
            phys = entry.device.phys or "n/a"
            show_message(
                f"  [{entry.score:>2}] {entry.device.path}: {entry.device.name} "
                f"(phys={phys}, keys={len(entry.keycodes)})"
            )

    # How long to wait for every physical key to be released before grabbing,
    # and how often to re-poll while waiting. Grabbing mid-press swallows the
    # release: the desktop already saw the key-down from the real device, never
    # sees the key-up, and from then on autorepeats the key forever (e.g. an
    # endless stream of '§') while treating fresh presses of it as duplicates —
    # the key looks dead. This happens on every (re)load where a key is still
    # down, most commonly the Enter keystroke that launched the restart command.
    RELEASE_WAIT_TIMEOUT_SECONDS = 2.0
    RELEASE_WAIT_POLL_INTERVAL_SECONDS = 0.01

    def _wait_for_all_keys_released(self, ranked: list[RankedKeyboard]) -> None:
        """Block until no selected device reports a physically held key.

        Args:
            ranked: The selected ranked devices about to be grabbed.

        Gives up after ``RELEASE_WAIT_TIMEOUT_SECONDS`` (a hardware-stuck key
        must not prevent startup) and logs which keys were still down so a
        stuck-key report can be correlated with the boot that caused it.
        """
        deadline = time.monotonic() + self.RELEASE_WAIT_TIMEOUT_SECONDS
        held: list[int] = []
        while True:
            held = []
            for entry in ranked:
                try:
                    held.extend(entry.device.active_keys())
                except OSError:
                    # Device vanished mid-wait; the subsequent grab() surfaces
                    # the error through the existing failure path.
                    continue
            if not held:
                return
            if time.monotonic() >= deadline:
                break
            time.sleep(self.RELEASE_WAIT_POLL_INTERVAL_SECONDS)
        self.logger.warn(
            "keyboard_finder.py_grab_with_keys_still_held",
            held_keycodes=sorted(set(held)),
        )

    def _grab_devices(self, ranked: list[RankedKeyboard]) -> None:
        """Grab each selected device so its events can be intercepted.

        Args:
            ranked: The selected ranked devices to exclusively grab.
        """
        self.log_entry(
            "keyboard_finder.py__grab_devices",
            devices_count=len(ranked),
        )
        self._wait_for_all_keys_released(ranked)
        grabbed: list[InputDevice] = []
        try:
            for entry in ranked:
                entry.device.grab()
                grabbed.append(entry.device)
        except OSError as error:
            self.logger.warn(
                "keyboard_finder.py_grab_failed",
                error=str(error),
            )
            for device in grabbed:
                try:
                    device.ungrab()
                except OSError:
                    pass
            for entry in ranked:
                self._close_device(entry.device)
            raise NoKeyboardDevicesError(
                "Keyboard changed while devices were being grabbed."
            ) from error

    def _close_device(self, device: InputDevice) -> None:
        """Best-effort close a discovery handle that was not returned to the caller.

        Args:
            device: The evdev handle to close.
        """
        try:
            device.close()
        except OSError as error:
            self.logger.warn(
                "keyboard_finder.py_close_failed",
                path=getattr(device, "path", "unknown"),
                error=str(error),
            )

    def _filter_by_preference(
        self,
        ranked: list[RankedKeyboard],
        preferred_keycodes: list[int] | None,
    ) -> list[RankedKeyboard]:
        """Move matching keyboards first while retaining every keyboard.
        Parameters: self - keyboard finder; ranked - scored keyboards; preferred_keycodes - optional key preferences.
        Returns: ordered keyboards.
        """
        print(f"self={object.__repr__(self)} ranked=<{len(ranked)} devices> preferred_keycodes={preferred_keycodes}", file=sys.stderr)
        if not preferred_keycodes:
            result = ranked
            print(f"result=<{len(result)} devices>", file=sys.stderr)
            return result
        preferred_set = set(preferred_keycodes)
        matched = [entry for entry in ranked if preferred_set.intersection(entry.keycodes)]
        unmatched = [entry for entry in ranked if not preferred_set.intersection(entry.keycodes)]
        self.log_entry(
            "keyboard_finder.py__filter_by_preference",
            preferred_keycodes=list(preferred_set),
            matched_count=len(matched),
        )
        result = matched + unmatched
        print(f"result=<{len(result)} devices>", file=sys.stderr)
        return result

    def _select_all_devices(self, ranked: list[RankedKeyboard]) -> list[RankedKeyboard]:
        """Return every keyboard candidate in ranked preference order.

        Args:
            ranked: Keyboard candidates ordered by physical-device preference.

        Returns:
            Every candidate. Scores affect diagnostic/order preference only;
            they never disable a connected keyboard.
        """
        self.log_entry(
            "keyboard_finder.py__select_all_devices",
            selected_count=len(ranked),
        )
        return list(ranked)
