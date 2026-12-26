"""Resolve keyboard layout from `localectl status` output.

This module provides LocalectlResolver which extracts the system keyboard layout
from ``localectl status`` and builds a curated keymap for supported layouts (fi, se).

Modules:
    - LocalectlResolver: Resolves keyboard layout using localectl command.
"""

import subprocess

import sys
from ..native import review_module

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
        """Read the primary layout name.
        Parameters: self - resolver; output - localectl status text.
        Returns: lowercase layout name or None.
        """
        print(f"self={object.__repr__(self)} output=<redacted>", file=sys.stderr)
        result = review_module().primary_layout(output)
        print(result, file=sys.stderr)
        return result

    def _build_keymap(self, layout: str) -> ResolvedKeymap | None:
        """Use the Nordic table on supported layouts.
        Parameters: self - resolver; layout - lowercase layout name.
        Returns: resolved keymap or None.
        """
        print(f"self={object.__repr__(self)} layout={layout}", file=sys.stderr)
        result = ResolvedKeymap(*review_module().nordic_keymap()) if layout in self.SUPPORTED_LAYOUTS else None
        print(result, file=sys.stderr)
        return result
