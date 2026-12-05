"""Resolve keyboard layout from `localectl status` output.

This module provides LocalectlResolver which extracts the system keyboard layout
from ``localectl status`` and builds a curated keymap for supported layouts (fi, se).

Modules:
    - LocalectlResolver: Resolves keyboard layout using localectl command.
"""

import subprocess

from evdev import ecodes

from ..base_component import BaseComponent
from .keymap_resolver import ResolvedKeymap


class LocalectlResolver(BaseComponent):
    """Resolve keyboard layout from ``localectl status`` output.

    Extracts the X11 layout name and builds a curated keymap for supported layouts
    (currently Finnish 'fi' and Swedish 'se'). Returns None if localectl is unavailable
    or the layout is not supported.
    """

    SUPPORTED_LAYOUTS = {"fi", "se"}

    def resolve(self) -> ResolvedKeymap | None:
        """Attempt to resolve the keyboard layout using localectl.

        Returns:
            A :class:`ResolvedKeymap` if successful, else ``None``.
        """
        self.log_entry("resolver_localectl.py_LocalectlResolver.resolve")
        try:
            result = subprocess.run(
                ["localectl", "status"],
                capture_output=True,
                text=True,
                check=False,
            )
        except (FileNotFoundError, OSError):
            self.log_entry("resolver_localectl.py__resolve_missing")
            return None
        if result.returncode != 0:
            self.log_entry(
                "resolver_localectl.py__resolve_failed",
                returncode=result.returncode,
                stderr=result.stderr.strip(),
            )
            return None

        layout = self._parse_layout(result.stdout)
        if not layout:
            return None
        return self._build_keymap(layout)

    def _parse_layout(self, output: str) -> str | None:
        """Extract the configured X11 layout from ``localectl status`` output.

        Args:
            output: Raw ``localectl status`` command output.

        Returns:
            Lowercase layout code (e.g., 'fi', 'se'), or ``None`` if not found.
        """
        self.log_entry("resolver_localectl.py__parse_layout")
        for raw_line in output.splitlines():
            line = raw_line.strip()
            if not line.startswith("X11 Layout:"):
                continue
            _, value = line.split(":", maxsplit=1)
            layout = value.strip().split(",", maxsplit=1)[0].lower()
            return layout or None
        return None

    def _build_keymap(self, layout: str) -> ResolvedKeymap | None:
        """Return a curated keymap for supported layouts.

        Args:
            layout: Lowercase two-letter layout code (e.g., 'fi', 'se').

        Returns:
            A :class:`ResolvedKeymap` for supported layouts, else ``None``.
        """
        self.log_entry(
            "resolver_localectl.py__build_keymap",
            layout=layout,
        )
        if layout not in self.SUPPORTED_LAYOUTS:
            return None

        code_to_char = {
            ecodes.KEY_SPACE: " ",
            ecodes.KEY_SLASH: "-",
            ecodes.KEY_DOT: ".",
            ecodes.KEY_COMMA: ",",
            # Dedicated Nordic letters on fi/se ISO: ö ä å. Apostrophe is
            # KEY_BACKSLASH (left of Enter); KEY_APOSTROPHE is ä.
            ecodes.KEY_SEMICOLON: "ö",
            ecodes.KEY_APOSTROPHE: "ä",
            ecodes.KEY_LEFTBRACE: "å",
            ecodes.KEY_GRAVE: "§",
            ecodes.KEY_BACKSLASH: "'",
            ecodes.KEY_102ND: "<",
            # On fi/se layouts the key right of 0 produces '+' unshifted.
            ecodes.KEY_MINUS: "+",
        }
        char_to_code = {
            " ": (ecodes.KEY_SPACE, False),
            "/": (ecodes.KEY_7, True),
            "-": (ecodes.KEY_SLASH, False),
            "_": (ecodes.KEY_SLASH, True),
            ".": (ecodes.KEY_DOT, False),
            ",": (ecodes.KEY_COMMA, False),
            ":": (ecodes.KEY_DOT, True),
            ";": (ecodes.KEY_COMMA, True),
            "ö": (ecodes.KEY_SEMICOLON, False),
            "Ö": (ecodes.KEY_SEMICOLON, True),
            "ä": (ecodes.KEY_APOSTROPHE, False),
            "Ä": (ecodes.KEY_APOSTROPHE, True),
            "å": (ecodes.KEY_LEFTBRACE, False),
            "Å": (ecodes.KEY_LEFTBRACE, True),
            "'": (ecodes.KEY_BACKSLASH, False),
            "*": (ecodes.KEY_BACKSLASH, True),
            "§": (ecodes.KEY_GRAVE, False),
            "±": (ecodes.KEY_GRAVE, True),
            "<": (ecodes.KEY_102ND, False),
            ">": (ecodes.KEY_102ND, True),
            # Shifted digit row and the +/? key (fi/se layouts), so commands
            # typed into the command overlay can use !, ", #, %, &, (, ), =, ?.
            "!": (ecodes.KEY_1, True),
            '"': (ecodes.KEY_2, True),
            "#": (ecodes.KEY_3, True),
            "%": (ecodes.KEY_5, True),
            "&": (ecodes.KEY_6, True),
            "(": (ecodes.KEY_8, True),
            ")": (ecodes.KEY_9, True),
            "=": (ecodes.KEY_0, True),
            "+": (ecodes.KEY_MINUS, False),
            "?": (ecodes.KEY_MINUS, True),
        }
        self.log_entry(
            "resolver_localectl.py__build_keymap_nordic_letters",
            layout=layout,
            a_diaeresis_keycode=ecodes.KEY_APOSTROPHE,
            o_diaeresis_keycode=ecodes.KEY_SEMICOLON,
            a_ring_keycode=ecodes.KEY_LEFTBRACE,
            apostrophe_keycode=ecodes.KEY_BACKSLASH,
        )
        return ResolvedKeymap(code_to_char=code_to_char, char_to_code=char_to_code)
