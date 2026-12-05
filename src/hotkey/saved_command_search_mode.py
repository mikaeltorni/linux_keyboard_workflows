"""Overlay controller for searching saved terminal commands with ``§e``.

The focused terminal cwd is discovered on a daemon thread because resolving it
uses X11 and ``/proc`` probes. The evdev hotkey loop only consumes a completed
result on later keyboard events, so opening or searching this overlay never
blocks desktop input forwarding.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from evdev import InputEvent, ecodes

from ..base_component import BaseComponent
from ..command_usage_store import format_relative_age
from ..hotkey_binding import HotkeyBinding
from ..keyboard.translator import KeyTranslator
from ..overlay.overlay_protocol import OverlayController
from ..saved_command_store import SavedCommand, SavedCommandStore
from .line_editor import LineEditor
from .wheel_direction import WheelDirection

RouteDecision = tuple[bool, HotkeyBinding | None, list[int] | None]

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SAVED_COMMAND_OVERLAY_COLOR = "rgba(42, 73, 118, 0.93)"


class SavedCommandSearchModeController(BaseComponent):
    """Search and select saved project/global commands without blocking input."""

    def __init__(
        self,
        store: SavedCommandStore,
        translator: KeyTranslator,
        overlay: OverlayController,
        project_path_resolver: Callable[[], str] | None = None,
        logger=None,
    ):
        """Initialize the search mode.

        Args:
            store: Runtime state used to filter and record selected commands.
            translator: Layout-aware key translator for query entry.
            overlay: Shared sequence overlay controller.
            project_path_resolver: Potentially blocking focused-terminal cwd
                resolver. It is always invoked in a daemon worker thread.
            logger: Shared application logger.
        """
        self.store = store
        self.translator = translator
        self.overlay = overlay
        self.project_path_resolver = project_path_resolver or _default_project_path_resolver
        self.active = False
        self.project_path: str | None = None
        self._editor = LineEditor()
        self._selection = 0
        self._state_lock = threading.RLock()
        self._resolution_generation = 0
        self._resolved_generation = 0
        self._resolved_project_path: str | None = None
        self._active_generation: int | None = None
        self._resolution_thread: threading.Thread | None = None
        self._usage_thread: threading.Thread | None = None
        super().__init__(logger)
        self.log_entry("saved_command_search_mode.py_SavedCommandSearchModeController.__init__")

    def prepare(self) -> None:
        """Prefetch the focused cwd after ``§`` without blocking the hotkey loop.

        The router calls this as soon as sequence capture starts. In the common
        case the lookup finishes before the following ``e`` key, allowing the
        full project list to appear on the first search frame. A generation id
        prevents a slower result from an older capture replacing a newer cwd.
        """
        with self._state_lock:
            self._resolution_generation += 1
            generation = self._resolution_generation
            worker = threading.Thread(
                target=self._resolve_project_path,
                args=(generation,),
                name="phrase-automation-command-cwd",
                daemon=True,
            )
            self._resolution_thread = worker
        worker.start()

    def enter(self) -> RouteDecision:
        """Open search with a prefetched project list or an auto-refreshing placeholder."""
        with self._state_lock:
            needs_prepare = self._resolution_generation == 0
        if needs_prepare:
            self.prepare()
        with self._state_lock:
            self.active = True
            self._active_generation = self._resolution_generation
            self.project_path = (
                self._resolved_project_path
                if self._resolved_generation == self._active_generation
                else None
            )
            self._editor.reset("")
            self._selection = 0
            rendered = self._render()
        self.overlay.set_color(SAVED_COMMAND_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        self.overlay.update(rendered)
        self.logger.info(
            "saved_command_search_mode.py_enter",
            state="ready" if self.project_path is not None else "resolving_project",
        )
        return False, None, None

    def handle(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
        forwarded_down: set[int] | None = None,
        forward: Callable[[InputEvent], RouteDecision] | None = None,
    ) -> RouteDecision:
        """Handle query editing, navigation, cancellation, and command selection.

        Args:
            event: Incoming evdev key event.
            shift_down: Pressed Shift keycodes for translated query text.
            ctrl_down: Whether Ctrl enables line-editor shortcuts.
            caps_lock: Caps Lock state for translated query text.
            forwarded_down: Pre-capture key presses that need their release
                forwarded to avoid stuck modifiers.
            forward: Router forwarding callback for such releases.

        Returns:
            A route decision, including a normal ``type_command`` binding when
            a saved command is selected.
        """
        if event.value == 0:
            if forwarded_down is not None and event.code in forwarded_down and forward is not None:
                return forward(event)
            return False, None, None
        if event.code == ecodes.KEY_ESC:
            self.reset()
            return False, None, None
        if event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._select_current()
        if event.code == ecodes.KEY_RIGHT and not ctrl_down:
            return self._select_current()
        if event.code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            results = self._results()
            if results:
                if event.code == ecodes.KEY_DOWN:
                    self._selection = (self._selection + 1) % len(results)
                else:
                    self._selection = (self._selection - 1) % len(results)
                self.overlay.update(self._render())
            return False, None, None
        if self._editor.apply_editing_key(event.code, ctrl_down):
            self._selection = 0
            self.overlay.update(self._render())
            return False, None, None
        if not ctrl_down:
            character = self._resolve_char(event.code, shift_down, caps_lock)
            if character and character.isprintable():
                self._editor.insert(character)
                self._selection = 0
                self.overlay.update(self._render())
        return False, None, None

    def handle_wheel(self, direction: WheelDirection) -> RouteDecision:
        """Move the highlighted saved command with a vertical wheel step.

        Args:
            direction: ``"up"`` or ``"down"`` list-navigation intent.

        Returns:
            A decision swallowing the wheel while the search list is active.
        """
        results = self._results()
        if results:
            if direction == "down":
                self._selection = (self._selection + 1) % len(results)
            else:
                self._selection = (self._selection - 1) % len(results)
            self.overlay.update(self._render())
        return False, None, None

    def reset(self) -> None:
        """Close search and restore the shared overlay's normal appearance."""
        with self._state_lock:
            if not self.active:
                return
            self.log_entry("saved_command_search_mode.py_reset")
            self.active = False
            self._active_generation = None
            self.project_path = None
            self._editor.reset("")
            self._selection = 0
        self.overlay.set_color(None)
        self.overlay.hide()

    def _resolve_project_path(self, generation: int) -> None:
        """Resolve cwd in a worker and refresh an active matching search view."""
        try:
            path = self.project_path_resolver()
        except Exception as error:  # pragma: no cover - platform boundary
            self.logger.warn("saved_command_search_mode.py_cwd_resolution_failed", error=str(error))
            path = None
        with self._state_lock:
            if generation != self._resolution_generation:
                return
            self._resolved_generation = generation
            self._resolved_project_path = path
            should_refresh = self.active and self._active_generation == generation
            if should_refresh:
                self.project_path = path
                self._selection = 0
                rendered = self._render()
            else:
                rendered = None
        self.logger.info(
            "saved_command_search_mode.py_project_resolved",
            project_path=path,
            refreshed=should_refresh,
        )
        if rendered is not None:
            self.overlay.update(rendered)

    def _results(self) -> list[SavedCommand]:
        """Return current query matches only after the project identity is known."""
        if self.project_path is None:
            return []
        return self.store.search(self._editor.buffer, project_path=self.project_path)

    def _select_current(self) -> RouteDecision:
        """Record and return the selected command through the standard type path."""
        results = self._results()
        if not results:
            return False, None, None
        selected = results[min(self._selection, len(results) - 1)]
        self._usage_thread = threading.Thread(
            target=self.store.record_use,
            kwargs={
                "command": selected.command,
                "scope": selected.scope,
                "project_path": selected.project_path,
            },
            name="phrase-automation-command-usage",
            daemon=True,
        )
        self._usage_thread.start()
        self.logger.info(
            "saved_command_search_mode.py_select",
            scope=selected.scope,
            project_path=selected.project_path,
            command_length=len(selected.command),
        )
        self.reset()
        return (
            False,
            HotkeyBinding(
                sequence="",
                action="type_command",
                description="Saved command",
                command=selected.command,
            ),
            None,
        )

    @property
    def query(self) -> str:
        """Return the current saved-command substring filter."""
        return self._editor.buffer

    def _render(self) -> str:
        """Render project state, query editor, matching commands, and use ages."""
        if self.project_path is None:
            return "saved commands: resolving focused project…\nsearch: " + self._editor.render()
        lines = [f"saved commands: {self.project_path}", f"search: {self._editor.render()}"]
        results = self._results()
        if not results:
            lines.append("(no matching saved commands)")
            return "\n".join(lines)
        descriptions = [entry.command for entry in results]
        age_column = max(len(description) for description in descriptions) + 6
        for index, entry in enumerate(results):
            age = _format_last_used(entry.last_used_at)
            marker = "▶ " if index == min(self._selection, len(results) - 1) else "  "
            line = f"{marker}{entry.command}"
            if age:
                line += f"{line.ljust(age_column + 2)}{age}"
            lines.append(line)
        return "\n".join(lines)

    def _resolve_char(self, keycode: int, shift_down: set[int], caps_lock: bool) -> str | None:
        """Translate a key using the same Shift/Caps behavior as other editors."""
        if shift_down:
            character = self.translator.keycode_to_shifted_char(keycode)
            if character:
                return character
        character = self.translator.keycode_to_char(keycode)
        if character and caps_lock and character.isalpha():
            return character.upper()
        return character


def _format_last_used(timestamp: float | None) -> str:
    """Return the compact last-used label shown beside one saved command."""
    if timestamp is None:
        return "never used"
    return f"{format_relative_age(time.time() - timestamp)} ago"


def _default_project_path_resolver() -> str:
    """Resolve the focused terminal cwd through the established launcher helper."""
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    from scripts.launcher_common import resolve_target_cwd

    return resolve_target_cwd(None)
