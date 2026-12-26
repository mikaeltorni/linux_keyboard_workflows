"""Resolve keyboard layout from `xmodmap -pke` output.

This module provides XmodmapResolver which extracts keycode mappings from the
X11 keymap using ``xmodmap -pke``. Requires a DISPLAY environment variable.

Modules:
    - XmodmapResolver: Resolves keyboard layout using xmodmap command.
"""

import os
import subprocess

from .key_table import KeyTable
from .keymap_resolver import ResolvedKeymap


class XmodmapResolver(KeyTable):
    """Resolve keyboard layout from ``xmodmap -pke`` output.

    Extracts keycode-to-character mappings from the X11 keymap. Requires DISPLAY
    environment variable to be set (X11 session). Returns None if xmodmap is unavailable
    or no mappings are found.
    """

    x11 = True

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
