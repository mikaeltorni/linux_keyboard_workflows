"""Interactive bind-directory overlay opened with F10.

The user presses the bare F10 function key (no § prefix, no modifier) to bind the focused terminal's
working directory to a new shorthand sequence. The overlay shows the resolved
path and a single-line editor for the sequence (without the § prefix). Enter
persists the binding through :mod:`src.shortcut_tool`; Esc cancels.

Components:
    - BindDirectoryModeController: Owns the overlay-driven bind flow.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path

from evdev import InputEvent, ecodes

from ..base_component import BaseComponent
from ..keyboard.translator import KeyTranslator
from ..overlay.overlay_protocol import OverlayController
from ..service_console import show_message
from ..shortcut_tool import bind_directory
from .line_editor import LineEditor
from .notes_keymap import BIND_DIRECTORY_KEYCODE

RouteDecision = tuple[bool, object | None, list[int] | None]

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BIND_DIRECTORY_OVERLAY_COLOR = "rgba(90, 130, 75, 0.92)"


class BindDirectoryModeController(BaseComponent):
    """Drive the F10 bind-directory overlay."""

    def __init__(
        self,
        config_path: str,
        translator: KeyTranslator,
        overlay: OverlayController,
        cwd_resolver: Callable[[], str] | None = None,
        bind_runner: Callable[..., int] | None = None,
        logger=None,
    ):
        """Initialize the controller with config path and UI dependencies.

        Args:
            config_path: Resolved JSON config file the running service uses.
            translator: Layout-aware keycode-to-character translator.
            overlay: Controller rendering the bind overlay.
            cwd_resolver: Callable returning the directory to bind; defaults to
                the focused terminal cwd via launcher helpers.
            bind_runner: Callable ``(sequence, path, config_path, replace=False)``
                returning an exit code, invoked on Enter; defaults to
                :func:`src.shortcut_tool.bind_directory`.
            logger: Debug logger instance used for entry logs.
        """
        self.config_path = config_path
        self.translator = translator
        self.overlay = overlay
        self.cwd_resolver = cwd_resolver or _default_cwd_resolver
        self.bind_runner = bind_runner or _default_bind_runner
        self.active = False
        self.target_path = ""
        self._editor = LineEditor()
        self._last_error = ""
        self._existing_sequence_binding: dict | None = None
        self._existing_path_binding: dict | None = None
        super().__init__(logger)
        self.log_entry("bind_directory_mode.py_BindDirectoryModeController.__init__")

    def open_for_trigger(self, keycode: int) -> RouteDecision | None:
        """Open bind-directory mode for the bare F10 function key.

        Args:
            keycode: The evdev key code of the console function key pressed.

        Returns:
            A route decision swallowing the key when the overlay opened, or
            ``None`` when the key is not the bind-directory key.
        """
        if keycode != BIND_DIRECTORY_KEYCODE:
            return None
        return self.enter()

    def enter(self, *, target_path: str | None = None) -> RouteDecision:
        """Open the bind overlay with the selected terminal directory.

        Parameters: self - bind-directory controller; target_path - taskbar working directory, if selected.
        Returns: a route decision swallowing the trigger key while the overlay opens.
        """
        print(f"self={object.__repr__(self)} target_path={target_path}")
        self.target_path = target_path if target_path is not None else self.cwd_resolver()
        self._last_error = ""
        self._existing_sequence_binding = None
        self._existing_path_binding = self._find_existing_binding_by_path(self.target_path)
        self.active = True
        self._editor.reset("")
        self.overlay.set_color(BIND_DIRECTORY_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        self.overlay.update(self._render())
        show_message(
            f"F10 bind directory open for {self.target_path}. "
            "Type shorthand, Enter save, Esc cancel."
        )
        self.log_entry("bind_directory_mode.py_enter", target_path=self.target_path)
        result = (False, None, None)
        print(result)
        return result

    def handle(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
        forwarded_down: set[int] | None = None,
        forward: Callable[[InputEvent], RouteDecision] | None = None,
    ) -> RouteDecision:
        """Handle keys while the bind-directory overlay is active.

        Args:
            event: Incoming evdev key event.
            shift_down: Shift keycodes currently held.
            ctrl_down: Whether Ctrl is held (word/line editing shortcuts).
            caps_lock: Whether Caps Lock is toggled on.
            forwarded_down: Keycodes pressed into the OS before bind mode opened.
            forward: Router callback that forwards and updates held-key state.

        Returns:
            A route decision swallowing handled keys or forwarding stuck releases.
        """
        self.log_entry(
            "bind_directory_mode.py_handle",
            event=event,
            target_path=self.target_path,
        )
        if event.value == 0:
            if (
                forwarded_down is not None
                and event.code in forwarded_down
                and forward is not None
            ):
                return forward(event)
            return False, None, None

        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._submit()
        if code == ecodes.KEY_ESC:
            self.reset()
            return False, None, None
        if self._editor.apply_editing_key(code, ctrl_down):
            self._refresh_existing_binding()
            self.overlay.update(self._render())
            return False, None, None
        if not ctrl_down:
            char = self._resolve_char(code, shift_down, caps_lock)
            if char and char.isprintable() and not char.isspace():
                self._editor.insert(char.lower())
                self._refresh_existing_binding()
                self.overlay.update(self._render())
        return False, None, None

    def _submit(self) -> RouteDecision:
        """Persist the typed shorthand via the bind runner."""
        sequence = self._editor.buffer.strip().lower()
        self.log_entry(
            "bind_directory_mode.py__submit",
            sequence=sequence,
            target_path=self.target_path,
        )
        if not sequence:
            self._last_error = "Shorthand cannot be empty"
            self.overlay.update(self._render())
            return False, None, None

        replace = (
            self._existing_sequence_binding is not None
            or self._existing_path_binding is not None
        )
        exit_code = self.bind_runner(
            sequence,
            self.target_path,
            self.config_path,
            replace=replace,
        )
        if exit_code != 0:
            self._last_error = (
                "Could not save binding (duplicate or prefix conflict)"
                if exit_code == 1
                else "Could not write config file"
            )
            self.overlay.update(self._render())
            return False, None, None

        self.reset()
        return False, None, None

    def reset(self) -> None:
        """Close bind-directory mode and restore the overlay's default appearance."""
        self.log_entry("bind_directory_mode.py_reset", active=self.active)
        if not self.active:
            return
        self.active = False
        self.target_path = ""
        self._last_error = ""
        self._existing_sequence_binding = None
        self._existing_path_binding = None
        self._editor.reset("")
        self.overlay.set_color(None)
        self.overlay.hide()

    def _render(self) -> str:
        """Return the overlay text showing cwd, optional warnings, and editor."""
        lines = [f"📁 {self.target_path}", f"shorthand: {self._editor.render()}"]
        if self._existing_path_binding:
            existing_sequence = self._existing_path_binding.get("sequence", "")
            lines.append(
                f"⚠ already bound as {existing_sequence} (Enter to replace, Esc to cancel)"
            )
        if self._existing_sequence_binding:
            existing_path = self._existing_sequence_binding.get("path", "")
            lines.append(
                f"⚠ shorthand already points to {existing_path} (Enter to replace, Esc to cancel)"
            )
        if self._last_error:
            lines.append(self._last_error)
        return "\n".join(lines)

    def _refresh_existing_binding(self) -> None:
        """Update the cached existing-sequence match for the current shorthand."""
        sequence = self._editor.buffer.strip().lower()
        self._existing_sequence_binding = self._find_existing_binding_by_sequence(sequence)

    def _load_config_bindings(self) -> list[dict]:
        """Return the on-disk config bindings list, or an empty list on failure."""
        try:
            with open(self.config_path, "r", encoding="utf-8") as config_file:
                data = json.load(config_file)
        except (OSError, json.JSONDecodeError):
            return []
        bindings = data.get("bindings") if isinstance(data, dict) else None
        return bindings if isinstance(bindings, list) else []

    def _find_existing_binding_by_sequence(self, sequence: str) -> dict | None:
        """Return the on-disk config binding matching ``sequence``, if any."""
        if not sequence:
            return None
        for entry in self._load_config_bindings():
            if isinstance(entry, dict) and entry.get("sequence") == sequence:
                return entry
        return None

    def _find_existing_binding_by_path(self, path: str) -> dict | None:
        """Return the on-disk config binding whose ``path`` equals ``path``, if any."""
        if not path:
            return None
        normalized = os.path.expanduser(os.path.expandvars(path))
        for entry in self._load_config_bindings():
            if isinstance(entry, dict) and entry.get("path") == normalized:
                return entry
        return None

    def _resolve_char(
        self,
        keycode: int,
        shift_down: set[int],
        caps_lock: bool,
    ) -> str | None:
        """Translate a key press into a character for shorthand entry."""
        if shift_down:
            char = self.translator.keycode_to_shifted_char(keycode)
            if char:
                return char
        char = self.translator.keycode_to_char(keycode)
        if char and caps_lock and char.isalpha():
            return char.upper()
        return char


def _default_cwd_resolver() -> str:
    """Return the focused terminal cwd, falling back to home."""
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    from scripts.launcher_common import resolve_target_cwd

    return resolve_target_cwd(None)


def _default_bind_runner(sequence: str, path: str, config_path: str, *, replace: bool = False) -> int:
    """Save a folder shortcut, commit it and restart the service.

    Parameters: sequence - keys; path - folder; config_path - file to change;
        replace - whether an existing shortcut may be overwritten.
    Returns: 0 when saved, otherwise the reason's exit status.
    """
    print(f"sequence={sequence} path={path} config_path={config_path} replace={replace}")
    result = bind_directory(sequence, path, config_path, *(["--replace"] if replace else []))
    print(result)
    return result
