"""Resolve keyboard layout from `dumpkeys --keys-only` output.

This module provides DumpkeysResolver which extracts keycode mappings from the
console keymap using ``dumpkeys --keys-only`` as a fallback strategy.

Modules:
    - DumpkeysResolver: Resolves keyboard layout using dumpkeys command.
"""

import subprocess

from .key_table import KeyTable
from .keymap_resolver import ResolvedKeymap


class DumpkeysResolver(KeyTable):
    """Resolve keyboard layout from ``dumpkeys --keys-only`` output.

    Extracts keycode-to-character mappings from the console keymap. Used as a fallback
    when localectl and xmodmap are unavailable. Returns None if dumpkeys is unavailable
    or no mappings are found.
    """

    def resolve(self) -> ResolvedKeymap | None:
        """Attempt to resolve the keyboard layout using dumpkeys.

        Returns:
            A :class:`ResolvedKeymap` if successful, else ``None``.
        """
        self.log_entry("resolver_dumpkeys.py_DumpkeysResolver.resolve")
        try:
            result = subprocess.run(
                ["dumpkeys", "--keys-only"],
                capture_output=True,
                text=True,
                check=False,
            )
        except (FileNotFoundError, OSError):
            self.log_entry("resolver_dumpkeys.py__resolve_missing")
            return None
        if result.returncode != 0:
            self.log_entry(
                "resolver_dumpkeys.py__resolve_failed",
                returncode=result.returncode,
                stderr=result.stderr.strip(),
            )
            return None

        return self._parse_output(result.stdout)
