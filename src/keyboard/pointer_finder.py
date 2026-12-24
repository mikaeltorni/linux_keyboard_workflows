"""Discovery logic for pointer devices that expose vertical wheel events."""

from evdev import InputDevice, ecodes, list_devices

from ..base_component import BaseComponent
from ..service_console import show_message
from .finder import is_own_relay_output


class PointerFinder(BaseComponent):
    """Locates and grabs pointer devices that report ``REL_WHEEL`` events."""

    def __init__(self, logger=None):
        """
        Initialize the pointer finder.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.log_entry("pointer_finder.py_PointerFinder.__init__")

    def find_pointers(self, exclude_paths: set[str] | None = None) -> list[InputDevice]:
        """Detect and grab wheel-capable pointer devices.

        Devices already monitored through another grab (for example a combo
        keyboard/trackpad node returned by :class:`KeyboardFinder`) are skipped
        via ``exclude_paths`` so the same ``/dev/input`` node is never opened
        twice.

        Foreign virtual relay outputs ARE eligible: when another program has
        exclusively grabbed the physical mouse, its uinput node is the only
        device still carrying wheel events, and only a grab (not a read-only
        monitor) stops those events from scrolling the desktop behind the
        § menu. Only this program's own uinput outputs are excluded, because
        grabbing those would echo our own forwarded events back forever.

        Args:
            exclude_paths: Device paths to omit from discovery.

        Returns:
            Grabbed pointer devices reporting ``REL_WHEEL``, possibly empty.
        """
        self.log_entry(
            "pointer_finder.py_find_pointers",
            exclude_paths=sorted(exclude_paths or ()),
        )
        excluded = exclude_paths or set()
        candidates: list[InputDevice] = []
        for path in sorted(list_devices()):
            if path in excluded:
                continue
            device = self._open_device(path)
            if device is None:
                continue
            try:
                rel_codes = device.capabilities().get(ecodes.EV_REL, [])
            except OSError as error:
                self.logger.warn(
                    "pointer_finder.py_capability_probe_failed",
                    path=path,
                    error=str(error),
                )
                self._close_device(device)
                continue
            if ecodes.REL_WHEEL not in rel_codes:
                self._close_device(device)
                continue
            if is_own_relay_output(device):
                self.log_entry(
                    "pointer_finder.py_ignore_own_relay_output",
                    path=device.path,
                    name=device.name,
                    phys=device.phys,
                )
                self._close_device(device)
                continue
            candidates.append(device)

        self._print_candidates(candidates)
        grabbed = self._grab_devices(candidates)
        self.log_entry(
            "pointer_finder.py_find_pointers_selected",
            selected_devices=[dev.path for dev in grabbed],
        )
        return grabbed

    def find_pointers_at_paths(
        self,
        paths: list[str],
        exclude_paths: set[str] | None = None,
    ) -> list[InputDevice]:
        """Grab cached wheel-capable paths without re-scanning ``/dev/input``.

        Args:
            paths: Previously discovered pointer event-device paths.
            exclude_paths: Keyboard paths that must not be opened twice.

        Returns:
            The currently available cached pointers that were grabbed.
        """
        self.log_entry(
            "pointer_finder.py_find_pointers_at_paths",
            path_count=len(paths),
        )
        excluded = exclude_paths or set()
        candidates: list[InputDevice] = []
        for path in sorted(paths):
            if path in excluded:
                continue
            device = self._open_device(path)
            if device is None:
                continue
            try:
                rel_codes = device.capabilities().get(ecodes.EV_REL, [])
            except OSError as error:
                self.logger.warn(
                    "pointer_finder.py_cached_capability_probe_failed",
                    path=path,
                    error=str(error),
                )
                self._close_device(device)
                continue
            if ecodes.REL_WHEEL not in rel_codes or is_own_relay_output(device):
                self._close_device(device)
                continue
            candidates.append(device)

        self._print_candidates(candidates)
        grabbed = self._grab_devices(candidates)
        self.log_entry(
            "pointer_finder.py_find_pointers_at_paths_selected",
            selected_devices=[dev.path for dev in grabbed],
        )
        return grabbed

    def discover_pointer_paths(self, exclude_paths: set[str] | None = None) -> list[str]:
        """Return wheel-capable paths without grabbing or monitoring them.

        Includes foreign virtual relay outputs (see :meth:`find_pointers`) so
        a § menu still captures wheel events when the physical mouse is
        exclusively owned by another relay.

        Args:
            exclude_paths: Keyboard paths that must not be considered pointers.

        Returns:
            Sorted current pointer paths suitable for later §-scoped capture.
        """
        excluded = exclude_paths or set()
        discovered: list[str] = []
        for path in sorted(list_devices()):
            if path in excluded:
                continue
            device = self._open_device(path)
            if device is None:
                continue
            try:
                rel_codes = device.capabilities().get(ecodes.EV_REL, [])
                if ecodes.REL_WHEEL in rel_codes and not is_own_relay_output(device):
                    discovered.append(path)
            except OSError as error:
                self.logger.warn(
                    "pointer_finder.py_discovery_capability_probe_failed",
                    path=path,
                    error=str(error),
                )
            finally:
                self._close_device(device)
        self.logger.info(
            "pointer_finder.py_discover_pointer_paths",
            path_count=len(discovered),
        )
        return discovered

    def _open_device(self, path: str) -> InputDevice | None:
        """Open an input device path, returning ``None`` when inaccessible."""
        self.log_entry("pointer_finder.py__open_device", path=path)
        try:
            return InputDevice(path)
        except OSError:
            return None

    def _print_candidates(self, candidates: list[InputDevice]) -> None:
        """Print discovered pointer candidates to the console."""
        if not candidates:
            return
        self.log_entry(
            "pointer_finder.py__print_candidates",
            candidate_count=len(candidates),
        )
        show_message("Pointer candidates (wheel-capable):")
        for device in candidates:
            phys = device.phys or "n/a"
            show_message(f"  {device.path}: {device.name} (phys={phys})")

    def _grab_devices(self, devices: list[InputDevice]) -> list[InputDevice]:
        """Grab each selected pointer so its wheel events can be intercepted.

        A pointer that cannot be grabbed (already owned by another client) is
        skipped with a warning so keyboard interception still starts normally.

        Args:
            devices: Wheel-capable devices discovered during this pass.

        Returns:
            The subset that was successfully grabbed.
        """
        if not devices:
            return []
        self.log_entry(
            "pointer_finder.py__grab_devices",
            devices_count=len(devices),
        )
        grabbed: list[InputDevice] = []
        for device in devices:
            try:
                device.grab()
            except OSError as error:
                self.logger.warn(
                    "pointer_finder.py_grab_failed",
                    path=getattr(device, "path", "unknown"),
                    error=str(error),
                )
                self._close_device(device)
                continue
            grabbed.append(device)
        return grabbed

    def _close_device(self, device: InputDevice) -> None:
        """Best-effort close of a discovery handle that will not be returned."""
        try:
            device.close()
        except OSError as error:
            self.logger.warn(
                "pointer_finder.py_close_failed",
                path=getattr(device, "path", "unknown"),
                error=str(error),
            )
