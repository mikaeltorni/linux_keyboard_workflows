"""Discovery logic for pointer devices that expose vertical wheel events."""

import sys

from evdev import InputDevice, ecodes, list_devices

from ..base_component import BaseComponent
from ..native import review_module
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
        """Grab current wheel devices including foreign relays.
        Parameters: self - finder; exclude_paths - nodes already monitored as keyboards.
        Returns: successfully grabbed pointers.
        """
        print(f"self={object.__repr__(self)} exclude_paths={exclude_paths}", file=sys.stderr)
        result = self.find_pointers_at_paths(list_devices(), exclude_paths)
        print(f"result=<{len(result)} devices>", file=sys.stderr)
        return result

    def find_pointers_at_paths(
        self, paths: list[str], exclude_paths: set[str] | None = None
    ) -> list[InputDevice]:
        """Grab wheel devices without repeating a global scan.
        Parameters: self - finder; paths - cached nodes; exclude_paths - nodes already monitored.
        Returns: successfully grabbed pointers.
        """
        print(f"self={object.__repr__(self)} paths={paths} exclude_paths={exclude_paths}", file=sys.stderr)
        candidates = self._wheel_devices(paths, exclude_paths, False)
        self._print_candidates(candidates)
        result = self._grab_devices(candidates)
        print(f"result=<{len(result)} devices>", file=sys.stderr)
        return result

    def discover_pointer_paths(self, exclude_paths: set[str] | None = None) -> list[str]:
        """Cache wheel paths without grabbing any device.
        Parameters: self - finder; exclude_paths - nodes already monitored.
        Returns: eligible paths in sorted order.
        """
        print(f"self={object.__repr__(self)} exclude_paths={exclude_paths}", file=sys.stderr)
        result = self._wheel_devices(list_devices(), exclude_paths, True)
        print(result, file=sys.stderr)
        return result

    def _wheel_devices(self, paths, excluded, discover):
        """Pass evdev operations to the native scanner.
        Parameters: self - finder; paths - input nodes; excluded - monitored nodes; discover - close handles and return paths.
        Returns: matching paths or open devices.
        """
        print(f"self={object.__repr__(self)} paths={paths} excluded={excluded} discover={discover}", file=sys.stderr)
        result = review_module().wheel_devices(
            paths, excluded or set(), (ecodes.EV_REL, ecodes.REL_WHEEL), discover,
            self._open_device, self._close_device, is_own_relay_output, self._warn_probe,
        )
        print(f"result=<{len(result)} devices>", file=sys.stderr)
        return result

    def _warn_probe(self, path, error):
        """Report a device lost during discovery.
        Parameters: self - finder; path - device node; error - operating system error.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path} error={error}", file=sys.stderr)
        self.logger.warn("pointer_finder.py_capability_probe_failed", path=path, error=error)
        print(None, file=sys.stderr)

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
