"""Resolve keyboard layout from `xmodmap -pke` output.

This module provides XmodmapResolver which extracts keycode mappings from the
X11 keymap using ``xmodmap -pke``. Requires a DISPLAY environment variable.

Modules:
    - XmodmapResolver: Resolves keyboard layout using xmodmap command.
"""

import os
import subprocess

from evdev import ecodes

from ..base_component import BaseComponent
from .constants import IGNORED_KEYSYMS, keysym_to_mapped_char
from .keymap_resolver import ResolvedKeymap


class XmodmapResolver(BaseComponent):
    """Resolve keyboard layout from ``xmodmap -pke`` output.

    Extracts keycode-to-character mappings from the X11 keymap. Requires DISPLAY
    environment variable to be set (X11 session). Returns None if xmodmap is unavailable
    or no mappings are found.
    """

    def resolve(self) -> ResolvedKeymap | None:
        """Attempt to resolve the keyboard layout using xmodmap.

        Returns:
            A :class:`ResolvedKeymap` if successful, else ``None``.
        """
        display = os.environ.get("DISPLAY")
        self.log_entry(
            "resolver_xmodmap.py_XmodmapResolver.resolve",
            display=display,
        )
        if not display:
            return None

        try:
            result = subprocess.run(
                ["xmodmap", "-pke"],
                capture_output=True,
                text=True,
                check=False,
            )
        except (FileNotFoundError, OSError):
            self.log_entry(
                "resolver_xmodmap.py__resolve_missing",
                display=display,
            )
            return None
        if result.returncode != 0:
            self.log_entry(
                "resolver_xmodmap.py__resolve_failed",
                returncode=result.returncode,
                stderr=result.stderr.strip(),
            )
            return None

        return self._parse_output(result.stdout)

    def _parse_output(self, output: str) -> ResolvedKeymap | None:
        """Parse xmodmap lines into char/code lookup tables.

        Args:
            output: Raw ``xmodmap -pke`` command output.

        Returns:
            A :class:`ResolvedKeymap` if any mappings were found, else ``None``.
        """
        self.log_entry("resolver_xmodmap.py__parse_output")
        char_to_code: dict[str, tuple[int, bool]] = {}
        code_to_char: dict[int, str] = {}

        for raw_line in output.splitlines():
            line = raw_line.strip()
            if not line.startswith("keycode"):
                continue

            parts = line.split()
            if len(parts) < 4 or parts[2] != "=":
                continue

            x_keycode = self._safe_int(parts[1])
            if x_keycode is None:
                continue

            evdev_keycode = x_keycode - 8
            if evdev_keycode not in self._valid_keycodes:
                continue

            base_char, shifted_char = self._extract_keysyms(parts[3:])
            if base_char:
                code_to_char.setdefault(evdev_keycode, base_char)
                char_to_code.setdefault(base_char, (evdev_keycode, False))
            if shifted_char and shifted_char != base_char:
                char_to_code.setdefault(shifted_char, (evdev_keycode, True))

        if char_to_code:
            self.log_entry(
                "resolver_xmodmap.py__parse_output_success",
                mapped_chars=len(char_to_code),
            )
            return ResolvedKeymap(code_to_char=code_to_char, char_to_code=char_to_code)
        return None

    def _extract_keysyms(self, keysyms: list[str]) -> tuple[str | None, str | None]:
        """Convert keysyms into base and shifted ASCII characters.

        Args:
            keysyms: List of keysym strings from a single keycode line.

        Returns:
            A tuple of (base_char, shifted_char), each possibly ``None``.
        """
        self.log_entry("resolver_xmodmap.py__extract_keysyms", keysym_count=len(keysyms))
        base_char = self._keysym_to_char(keysyms[0]) if keysyms else None
        shifted_char = self._keysym_to_char(keysyms[1]) if len(keysyms) > 1 else None
        return base_char, shifted_char

    def _keysym_to_char(self, keysym: str | None) -> str | None:
        """Translate a keysym string into a single character.

        Args:
            keysym: The keysym name or character to translate.

        Returns:
            A single-character string if translation succeeds, else ``None``.
        """
        self.log_entry(
            "resolver_xmodmap.py__keysym_to_char",
            keysym=keysym,
        )
        normalized = self._normalize_keysym(keysym)
        if not normalized:
            return None
        if self._is_direct_keysym_char(keysym):
            return keysym
        return keysym_to_mapped_char(keysym, normalized)

    def _normalize_keysym(self, keysym: str | None) -> str | None:
        """Normalize a keysym string for lookup, filtering unsupported values.

        Args:
            keysym: Raw keysym string.

        Returns:
            Lowercase normalized form, or ``None`` if the keysym is empty or ignored.
        """
        self.log_entry("resolver_xmodmap.py__normalize_keysym", keysym=keysym)
        if not keysym:
            return None
        lowered = keysym.lower()
        if lowered in IGNORED_KEYSYMS:
            return None
        return lowered

    def _is_direct_keysym_char(self, keysym: str) -> bool:
        """Return True when the keysym is already a printable character.

        Args:
            keysym: The keysym string to check.

        Returns:
            ``True`` if the keysym is a single printable ASCII character.
        """
        self.log_entry("resolver_xmodmap.py__is_direct_keysym_char", keysym=keysym)
        return len(keysym) == 1 and keysym.isprintable()

    def _safe_int(self, value: str) -> int | None:
        """Convert a string to int, returning None on failure.

        Args:
            value: String representation of an integer.

        Returns:
            The parsed integer, or ``None`` if conversion fails.
        """
        self.log_entry("resolver_xmodmap.py__safe_int", value=value)
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @property
    def _valid_keycodes(self) -> set[int]:
        """Return the set of valid EV_KEY keycodes.

        Returns:
            The set of evdev key codes whose name starts with ``KEY_``.
        """
        self.log_entry("resolver_xmodmap.py__valid_keycodes")
        return {
            code for name, code in ecodes.ecodes.items() if str(name).startswith("KEY_")
        }
