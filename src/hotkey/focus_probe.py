"""Probe whether an editable text widget currently has keyboard focus.

The notes overlay types a selected note into the focused application via
synthetic keystrokes. When nothing editable is focused (e.g. the desktop is
clicked), the keystrokes leak into whatever window happens to be active
(scrolling lists, triggering shortcuts, ...). Before pasting, the notes mode
asks this probe whether an editable text field is focused.

Strategy (X11):
    1. Resolve the active window via ``_NET_ACTIVE_WINDOW`` and read its
       ``WM_CLASS`` and ``_NET_WM_PID``.
    2. A desktop-shell window class (gnome-shell, the gjs desktop-icons
       window) means the desktop itself is focused: definitively **not** a
       text target (``False``).
    3. Otherwise look the owning application up in the AT-SPI registry by PID
       and search its active window for the FOCUSED descendant. An accessible
       with the EDITABLE state (or a terminal role) answers ``True``; a
       focused non-editable widget answers ``False``.
    4. Apps that do not expose themselves over AT-SPI at all (kitty and other
       non-toolkit apps) yield ``None`` ("unknown").

The probe is deliberately fail-open: any error or ``None`` result lets the
paste proceed as before. Only a definitive "no editable text is focused"
answer (``False``) blocks it. Scanning every AT-SPI application for FOCUSED
states is deliberately avoided: the shell keeps stale FOCUSED flags on its own
widgets, which made a whole-desktop scan report false negatives.
"""

from __future__ import annotations

import codecs
import re
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

from ..base_component import BaseComponent

# Window classes owned by the desktop shell itself: focusing them means the
# user clicked the desktop (or an overview surface), never a text field. The
# gjs entry covers GNOME's Desktop Icons NG extension window.
_DESKTOP_WM_CLASSES = frozenset(
    {
        "gnome-shell",
        "gjs",
        "com.rastersoft.ding",
        "desktop_window",
        "nautilus-desktop",
        "mutter-x11-frames",
    }
)

# AT-SPI roles that accept typed text even without the EDITABLE state.
_EDITABLE_ROLE_NAMES = frozenset({"terminal"})

# Bounded search so a pathological accessibility tree cannot stall a paste.
_MAX_DEPTH = 30
_MAX_NODES = 3000


@dataclass(frozen=True)
class FocusedKittyWindow:
    """X11 identity of the currently focused Kitty OS window.

    Attributes:
        window_id: Decimal X11 window id from ``_NET_ACTIVE_WINDOW``.
        pid: Owning Kitty process id from ``_NET_WM_PID``.
        title: Human-readable ``_NET_WM_NAME``.
    """

    window_id: int
    pid: int
    title: str


# Published by the background focus poller. Input handlers never wait for X11.
active_kitty: FocusedKittyWindow | None = None


def xprop_active_window_id(
    *, run: Callable[..., object] | None = None
) -> int | None:
    """Return the active X11 window id, or ``None`` when it cannot be read.

    Args:
        run: Optional ``subprocess.run`` replacement used by tests and the
            background focused-note tracker.
    """
    run_command = run or subprocess.run
    try:
        root = run_command(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except Exception:
        return None
    match = re.search(
        r"window id # (0x[0-9a-fA-F]+)",
        str(getattr(root, "stdout", "") or ""),
    )
    if match is None:
        return None
    try:
        window_id = int(match.group(1), 16)
    except ValueError:
        return None
    return window_id or None


def xprop_active_kitty_window(
    *,
    run: Callable[..., object] | None = None,
    window_id: int | None = None,
) -> Optional[FocusedKittyWindow]:
    """Return the focused Kitty window's X11 identity.

    One identity probe supports title-scoped review and exact mapping from the
    focused Kitty window to its attached ACC tmux client.

    Returns:
        A :class:`FocusedKittyWindow` when Kitty owns focus, or ``None`` when
        focus is elsewhere, required properties are missing, or xprop fails.
        ``window_id`` lets a background caller reuse an already-probed active
        id instead of asking the X server twice.
    """
    run_command = run or subprocess.run
    active_window_id = window_id
    if active_window_id is None:
        active_window_id = xprop_active_window_id(run=run_command)
    if active_window_id is None or active_window_id <= 0:
        return None
    try:
        window = run_command(
            [
                "xprop",
                "-id",
                hex(active_window_id),
                "WM_CLASS",
                "_NET_WM_NAME",
                "_NET_WM_PID",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except Exception:
        return None
    output = str(getattr(window, "stdout", "") or "")
    class_match = re.search(r"WM_CLASS\(STRING\) = (.*)", output)
    classes = [
        value.lower()
        for value in re.findall(r'"([^"]*)"', class_match.group(1) if class_match else "")
    ]
    if not any("kitty" in name for name in classes):
        return None
    title_match = re.search(
        r'_NET_WM_NAME\((?:UTF8_STRING|STRING)\) = "(.*)"', output
    )
    if title_match is None:
        return None
    pid_match = re.search(r"_NET_WM_PID\(CARDINAL\) = (\d+)", output)
    if pid_match is None:
        return None
    # xprop already returns Unicode. Decode only its quoted-string escapes;
    # decoding the whole UTF-8 string as unicode_escape corrupts ·N and Nordic
    # names, preventing ACC's exact-title history/transfer lookup from matching.
    title = re.sub(
        r'\\(?:[\\"nrt]|[0-7]{1,3})',
        lambda match: codecs.decode(match.group(0), "unicode_escape"),
        title_match.group(1),
    )
    title = title.strip()
    if not title:
        return None
    return FocusedKittyWindow(
        window_id=active_window_id,
        pid=int(pid_match.group(1)),
        title=title,
    )


def xprop_active_kitty_window_title() -> Optional[str]:
    """Return the focused Kitty title for the ``F4`` review shortcut.

    Returns:
        The focused Kitty window title, or ``None`` when Kitty is not focused.
    """
    focused = xprop_active_kitty_window()
    return focused.title if focused is not None else None


def xprop_active_kitty_window_center() -> Optional[tuple[int, int]]:
    """Return the focused Kitty center for existing confirmation overlays.

    Parameters: none.
    Returns: screen center coordinates, or None when unavailable.
    """
    print("parameters=none")
    geometry = xprop_active_kitty_window_geometry()
    result = geometry[:2] if geometry is not None else None
    print(result)
    return result


def pointer_position() -> Optional[tuple[int, int]]:
    """Read the pointer's screen position on the caller's worker.

    Parameters: none.
    Returns: screen X/Y, or None when unavailable.
    """
    print("parameters=none")
    try:
        output = subprocess.run(
            ["xdotool", "getmouselocation", "--shell"],
            capture_output=True, text=True, timeout=2, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        output = ""
    match = re.search(r"^X=(-?\d+)\nY=(-?\d+)$", output, re.MULTILINE)
    result = (int(match.group(1)), int(match.group(2))) if match else None
    print(result)
    return result


def xprop_active_kitty_window_geometry() -> Optional[tuple[int, int, int, int]]:
    """Probe focused Kitty center and dimensions on the caller's worker.

    Parameters: none.
    Returns: center X/Y and width/height in screen pixels, or None.
    """
    print("parameters=none")
    try:
        root = subprocess.run(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        match = re.search(r"window id # (0x[0-9a-fA-F]+)", root.stdout)
        if match is None or int(match.group(1), 16) == 0:
            print(None)
            return None
        window_id = match.group(1)
        window = subprocess.run(
            ["xprop", "-id", window_id, "WM_CLASS"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        class_match = re.search(r"WM_CLASS\(STRING\) = (.*)", window.stdout)
        classes = [
            value.lower()
            for value in re.findall(
                r'"([^"]*)"', class_match.group(1) if class_match else ""
            )
        ]
        if not any("kitty" in name for name in classes):
            print(None)
            return None
        info = subprocess.run(
            ["xwininfo", "-id", window_id],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except Exception:
        print(None)
        return None
    result = _parse_kitty_window_geometry(info.stdout or "")
    print(result)
    return result


def _parse_kitty_window_geometry(output: str) -> Optional[tuple[int, int, int, int]]:
    """Read absolute origin and positive dimensions from xwininfo output.

    Parameters: output - raw xwininfo response for the focused Kitty window.
    Returns: center X/Y and width/height, or None for incomplete geometry.
    """
    print(f"output={output}")
    fields: dict[str, int] = {}
    for line in output.splitlines():
        stripped = line.strip()
        for key, prefix in (
            ("x", "Absolute upper-left X:"),
            ("y", "Absolute upper-left Y:"),
            ("w", "Width:"),
            ("h", "Height:"),
        ):
            if stripped.startswith(prefix):
                try:
                    fields[key] = int(stripped.split(":", 1)[1].strip())
                except ValueError:
                    pass
    if not all(k in fields for k in ("x", "y", "w", "h")):
        print(None)
        return None
    if fields["w"] <= 0 or fields["h"] <= 0:
        print(None)
        return None
    result = (fields["x"] + fields["w"] // 2, fields["y"] + fields["h"] // 2,
              fields["w"], fields["h"])
    print(result)
    return result


class FocusProbe(BaseComponent):
    """Answer "is an editable text field focused right now?".

    The active-window lookup is supplied as an injectable callable so the
    decision logic can be unit tested without a display server. In production
    it defaults to an xprop/AT-SPI-backed implementation that fails open
    (``None``) on any error.
    """

    def __init__(
        self,
        active_window_provider: Optional[
            Callable[[], Optional[tuple[list[str], Optional[int]]]]
        ] = None,
        logger=None,
    ):
        """Initialize the probe with an optional active-window override.

        Args:
            active_window_provider: Callable returning ``(wm_classes, pid)``
                for the active window (lowercased class strings), or ``None``
                when it cannot be determined. Defaults to the xprop-backed
                implementation.
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger=logger)
        self._active_window_provider = (
            active_window_provider or self._xprop_active_window
        )

    def editable_text_focused(self) -> Optional[bool]:
        """Return whether the focused widget accepts text, or None if unknown.

        Returns:
            ``True`` when the active window's focused accessible is editable
            text, ``False`` when the desktop shell is focused or a focused
            non-editable widget was found, and ``None`` when focus could not
            be determined (fail-open).
        """
        try:
            window = self._active_window_provider()
        except Exception as error:  # Fail open: never block on probe errors.
            self.log_entry("focus_probe.py_editable_text_focused", error=str(error))
            return None
        if window is None:
            self.log_entry("focus_probe.py_editable_text_focused", window=None)
            return None
        wm_classes, pid = window
        if any(name in _DESKTOP_WM_CLASSES for name in wm_classes):
            self.log_entry(
                "focus_probe.py_editable_text_focused",
                wm_classes=wm_classes,
                verdict="desktop",
            )
            return False
        verdict = self._atspi_editable_for_pid(pid) if pid else None
        self.log_entry(
            "focus_probe.py_editable_text_focused",
            wm_classes=wm_classes,
            pid=pid,
            verdict=verdict,
        )
        return verdict

    @staticmethod
    def _xprop_active_window() -> Optional[tuple[list[str], Optional[int]]]:
        """Return the active window's lowercased WM_CLASS list and PID.

        Returns:
            ``(wm_classes, pid)`` from ``_NET_ACTIVE_WINDOW``, or ``None``
            when there is no active window or xprop is unavailable.
        """
        root = subprocess.run(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        match = re.search(r"window id # (0x[0-9a-fA-F]+)", root.stdout)
        if match is None or int(match.group(1), 16) == 0:
            return None
        window = subprocess.run(
            ["xprop", "-id", match.group(1), "WM_CLASS", "_NET_WM_PID"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        wm_classes = [
            value.lower() for value in re.findall(r'"([^"]*)"', window.stdout)
        ]
        pid_match = re.search(r"_NET_WM_PID\(CARDINAL\) = (\d+)", window.stdout)
        pid = int(pid_match.group(1)) if pid_match else None
        if not wm_classes and pid is None:
            return None
        return wm_classes, pid

    def _atspi_editable_for_pid(self, pid: int) -> Optional[bool]:
        """Ask AT-SPI whether the app owning ``pid`` focuses editable text.

        Args:
            pid: Process id of the active window's application.

        Returns:
            ``True``/``False`` when the app exposes a FOCUSED descendant, and
            ``None`` when the app is not in the AT-SPI registry (common for
            non-toolkit apps such as kitty) or on any error.
        """
        try:
            import gi

            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi  # type: ignore

            desktop = Atspi.get_desktop(0)
            for app_index in range(desktop.get_child_count()):
                application = desktop.get_child_at_index(app_index)
                if application is None:
                    continue
                try:
                    if application.get_process_id() != pid:
                        continue
                except Exception:
                    continue
                budget = [_MAX_NODES]
                focused = self._find_focused(application, Atspi, 0, budget)
                if focused is None:
                    return None
                states = focused.get_state_set()
                if states is not None and states.contains(
                    Atspi.StateType.EDITABLE
                ):
                    return True
                return focused.get_role_name().lower() in _EDITABLE_ROLE_NAMES
            return None
        except Exception:
            return None

    def _find_focused(self, accessible, atspi, depth: int, budget: list[int]):
        """Depth-first search for a descendant carrying the FOCUSED state."""
        if depth > _MAX_DEPTH or budget[0] <= 0:
            return None
        budget[0] -= 1
        try:
            states = accessible.get_state_set()
            if states is not None and states.contains(atspi.StateType.FOCUSED):
                return accessible
            for child_index in range(accessible.get_child_count()):
                child = accessible.get_child_at_index(child_index)
                if child is None:
                    continue
                found = self._find_focused(child, atspi, depth + 1, budget)
                if found is not None:
                    return found
        except Exception:
            return None
        return None
