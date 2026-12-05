"""Emit keystrokes via uinput to type text or replay suppressed keys."""

import time
from typing import Callable

from evdev import ecodes, UInput

from .base_component import BaseComponent
from .keyboard.translator import KeyTranslator

# Minimum gap between consecutive synthetic keystrokes. Without it, uinput
# floods events faster than the focused application can buffer them, so a
# typed command like "cd /home/mk/projects/linux_hotkey_setup" arrives
# truncated (e.g. "cd /home/mk/projec"). A couple of milliseconds is
# imperceptible but keeps terminals and editors from dropping characters.
DEFAULT_KEY_DELAY_SECONDS = 0.004


class KeystrokeEmitter(BaseComponent):
    """Handles typing strings and replaying key codes through uinput."""

    def __init__(
        self,
        translator: KeyTranslator,
        logger=None,
        key_delay_seconds: float = DEFAULT_KEY_DELAY_SECONDS,
    ):
        """
        Initialize the emitter with a translator.

        Args:
            translator: Utility to translate characters to key codes.
            logger: Debug logger instance used for entry logs.
            key_delay_seconds: Pause inserted after each emitted character to
                stop the focused application from dropping keystrokes.
        """
        self.translator = translator
        self.key_delay_seconds = key_delay_seconds
        self._caps_lock_reader: Callable[[], bool] | None = None
        super().__init__(logger)
        self.log_entry(
            "keystroke_emitter.py_KeystrokeEmitter.__init__",
            translator=translator,
            key_delay_seconds=key_delay_seconds,
        )

    def set_caps_lock_reader(self, reader: Callable[[], bool] | None) -> None:
        """
        Register a callable reporting whether Caps Lock is currently active.

        When Caps Lock is on, the kernel inverts the case of alphabetic keys,
        so a config string like "Hello" would otherwise be typed as "hELLO".
        The reader lets ``type_text`` detect that state and compensate, so the
        end result matches the config exactly regardless of Caps Lock.

        Args:
            reader: Callable returning True when Caps Lock is active, or None
                to disable compensation (assume Caps Lock is off).
        """
        self.log_entry(
            "keystroke_emitter.py_set_caps_lock_reader",
            has_reader=reader is not None,
        )
        self._caps_lock_reader = reader

    def _caps_lock_active(self) -> bool:
        """Return whether Caps Lock is active per the registered reader.

        Returns:
            ``True`` when a reader is registered and reports Caps Lock on;
            ``False`` when no reader is set or the reader raises.
        """
        self.log_entry("keystroke_emitter.py__caps_lock_active")
        if self._caps_lock_reader is None:
            return False
        try:
            return bool(self._caps_lock_reader())
        except Exception:  # pragma: no cover - defensive; never block typing
            return False

    def emit_keycodes(self, ui: UInput, keycodes: list[int]) -> None:
        """
        Replay the provided key codes as press and release pairs.

        Args:
            ui: The uinput device used to emit synthetic events.
            keycodes: Sequence of evdev key codes to replay.
        """
        self.log_entry(
            "keystroke_emitter.py_emit_keycodes",
            keycodes_count=len(keycodes),
        )
        for code in keycodes:
            self._press_and_release(ui, code, needs_shift=False)

    def emit_chord(self, ui: UInput, modifiers: list[int], keycode: int) -> None:
        """Emit a modifier chord such as Ctrl+V in a single synced burst.

        Holds every modifier, taps ``keycode``, then releases the modifiers in
        reverse order and flushes once.

        Args:
            ui: The uinput device used to emit synthetic events.
            modifiers: Modifier key codes held for the duration of the chord.
            keycode: The key tapped while the modifiers are held.
        """
        self.log_entry(
            "keystroke_emitter.py_emit_chord",
            modifiers=modifiers,
            keycode=keycode,
        )
        for modifier in modifiers:
            ui.write(ecodes.EV_KEY, modifier, 1)
        ui.write(ecodes.EV_KEY, keycode, 1)
        ui.write(ecodes.EV_KEY, keycode, 0)
        for modifier in reversed(modifiers):
            ui.write(ecodes.EV_KEY, modifier, 0)
        ui.syn()

    def type_text(
        self,
        ui: UInput,
        text: str,
        append_enter: bool = False,
        key_delay_seconds: float | None = None,
        initial_delay_seconds: float = 0.0,
    ) -> None:
        """
        Type text into the currently focused window using uinput.

        Args:
            ui: The uinput device used to emit synthetic events.
            text: String content to type.
            append_enter: Whether to send Enter after the text.
            key_delay_seconds: Optional per-call pause after each emitted
                character. When omitted, the emitter default is used.
            initial_delay_seconds: Optional bounded pause before the first
                key, allowing a newly focused target to accept input.
        """
        caps_lock_active = self._caps_lock_active()
        delay = self.key_delay_seconds if key_delay_seconds is None else key_delay_seconds
        self.log_entry(
            "keystroke_emitter.py_type_text",
            text=text,
            append_enter=append_enter,
            caps_lock_active=caps_lock_active,
            key_delay_seconds=delay,
            initial_delay_seconds=initial_delay_seconds,
        )
        if initial_delay_seconds > 0 and (text or append_enter):
            time.sleep(initial_delay_seconds)
        for char in text:
            translation = self.translator.char_to_keycode(char)
            if not translation:
                continue
            code, needs_shift = translation
            # Caps Lock inverts the case of alphabetic keys at the kernel
            # level, so flip the Shift requirement for letters to cancel it
            # out and reproduce the configured character exactly.
            if caps_lock_active and char.isalpha():
                needs_shift = not needs_shift
            self._press_and_release(ui, code, needs_shift)
            if delay > 0:
                time.sleep(delay)
        if append_enter:
            self._press_and_release(ui, ecodes.KEY_ENTER, needs_shift=False)

    def _press_and_release(self, ui: UInput, keycode: int, needs_shift: bool) -> None:
        """Emit a single key press and release, optionally with Shift held.

        Args:
            ui: The uinput device used to emit synthetic key events.
            keycode: The evdev key code to press and release.
            needs_shift: Whether to wrap the keystroke in Shift press/release.
        """
        self.log_entry(
            "keystroke_emitter.py__press_and_release",
            keycode=keycode,
            needs_shift=needs_shift,
        )
        if needs_shift:
            ui.write(ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 1)
        ui.write(ecodes.EV_KEY, keycode, 1)
        ui.write(ecodes.EV_KEY, keycode, 0)
        if needs_shift:
            ui.write(ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0)
        ui.syn()
