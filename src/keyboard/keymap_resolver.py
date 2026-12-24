"""Build keycode mappings from the active system keyboard layout.

This module provides ResolvedKeymap dataclass and SystemKeymapResolver which
orchestrates multiple resolution strategies to detect the current keyboard layout.

Resolution order:
1. ``localectl status`` — system keyboard layout (curated for fi/se)
2. ``xmodmap -pke`` — X11 keymap (requires DISPLAY)
3. ``dumpkeys --keys-only`` — console keymap fallback

Modules:
    - ResolvedKeymap: Bidirectional keycode-to-character mapping dataclass.
    - SystemKeymapResolver: Orchestrates layout detection strategies with logging.
"""

from dataclasses import dataclass


@dataclass
class ResolvedKeymap:
    """Bidirectional mapping derived from the detected system keymap.

    Attributes:
        code_to_char: Maps EV_KEY codes to their base (unshifted) character.
        char_to_code: Maps characters to a tuple of (EV_KEY code, is_shifted).
    """

    code_to_char: dict[int, str]
    char_to_code: dict[str, tuple[int, bool]]


class _BaseKeymapResolver:
    """Core keymap resolver without logging.

    Orchestrates keyboard layout detection using multiple strategies.
    Tries localectl, xmodmap, and dumpkeys in order to build a layout-aware
    keycode mapping. Returns None if no strategy succeeds.
    """

    def __init__(self):
        """Initialize the resolver with imported strategy classes."""
        from .resolver_localectl import LocalectlResolver  # noqa: F811
        from .resolver_xmodmap import XmodmapResolver  # noqa: F811
        from .resolver_dumpkeys import DumpkeysResolver  # noqa: F811

        self._strategies = [
            ("localectl", LocalectlResolver()),
            ("xmodmap", XmodmapResolver()),
            ("dumpkeys", DumpkeysResolver()),
        ]

    def resolve(self) -> ResolvedKeymap | None:
        """Attempt to build a layout-aware mapping using all strategies.

        Returns:
            A :class:`ResolvedKeymap` if any strategy succeeds, else ``None``.
        """
        for name, resolver in self._strategies:
            try:
                mapping = resolver.resolve()
                if mapping:
                    return mapping
            except Exception as e:
                show_message(f"Warning: {name} resolution failed: {e}")

        show_message(
            "Warning: Could not detect system keymap. Falling back to built-in defaults; "
            "special characters may not match your layout."
        )
        return None


# Backward compatibility — provide BaseComponent wrapper for existing code
from ..base_component import BaseComponent  # noqa: E402, F811
from ..service_console import show_message  # noqa: E402

# Import constants and resolver classes for delegation methods
from .constants import IGNORED_KEYSYMS, KEYSYM_SYMBOL_MAP  # noqa: E402, F811
from .resolver_localectl import LocalectlResolver  # noqa: E402, F811
from .resolver_xmodmap import XmodmapResolver  # noqa: E402, F811
from .resolver_dumpkeys import DumpkeysResolver  # noqa: E402, F811


class SystemKeymapResolver(BaseComponent):
    """Orchestrates keyboard layout detection with debug logging.

    This class wraps :class:`_BaseKeymapResolver` to add log_entry calls
    while maintaining backward compatibility with existing code.
    """

    def __init__(self, logger=None):
        """
        Initialize the resolver with optional debug logging.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self._resolver = _BaseKeymapResolver()
        # Delegate instances for backward-compatible method access (tests)
        self._localectl_resolver = LocalectlResolver(logger=logger)
        self._xmodmap_resolver = XmodmapResolver(logger=logger)
        self._dumpkeys_resolver = DumpkeysResolver(logger=logger)
        self.log_entry("system_keymap_resolver.py_SystemKeymapResolver.__init__")

    @property
    def _valid_keycodes(self):
        """Return the set of valid EV_KEY keycodes (delegated to xmodmap resolver).

        Returns:
            The set of EV_KEY codes considered valid by the xmodmap resolver.
        """
        self.log_entry("system_keymap_resolver.py__valid_keycodes")
        return self._xmodmap_resolver._valid_keycodes

    def resolve(self) -> ResolvedKeymap | None:
        """Attempt to build a layout-aware mapping with logging.

        Uses delegation methods so that subclassing/mocking works correctly.

        Returns:
            A :class:`ResolvedKeymap` if any strategy succeeds, else ``None``.
        """
        self.log_entry("system_keymap_resolver.py_resolve")
        # Try each strategy via delegation methods (allows mocking in tests)
        result = self._resolve_from_localectl()
        if result:
            return result
        result = self._resolve_from_xmodmap()
        if result:
            return result
        result = self._resolve_from_dumpkeys()
        if result:
            return result

        show_message(
            "Warning: Could not detect system keymap. Falling back to built-in defaults; "
            "special characters may not match your layout."
        )
        return None

    # ── Delegation methods for backward-compatible test access ──────────

    def _parse_localectl_layout(self, output: str) -> str | None:
        """Parse localectl status output to extract the X11 layout.

        Args:
            output: Raw text emitted by ``localectl status``.

        Returns:
            The detected X11 layout code, or ``None`` when absent.
        """
        self.log_entry("system_keymap_resolver.py__parse_localectl_layout")
        return self._localectl_resolver._parse_layout(output)

    def _resolve_from_localectl(self) -> ResolvedKeymap | None:
        """Resolve keyboard layout using localectl.

        Returns:
            A :class:`ResolvedKeymap` on success, else ``None``.
        """
        self.log_entry("system_keymap_resolver.py__resolve_from_localectl")
        return self._localectl_resolver.resolve()

    def _build_known_layout_keymap(self, layout: str) -> ResolvedKeymap | None:
        """Build a curated keymap for a known layout code.

        Args:
            layout: X11 layout code (for example ``fi`` or ``se``).

        Returns:
            A curated :class:`ResolvedKeymap`, or ``None`` for unknown layouts.
        """
        self.log_entry("system_keymap_resolver.py__build_known_layout_keymap", layout=layout)
        return self._localectl_resolver._build_keymap(layout)

    def _resolve_from_xmodmap(self) -> ResolvedKeymap | None:
        """Resolve keyboard layout using xmodmap.

        Returns:
            A :class:`ResolvedKeymap` on success, else ``None``.
        """
        self.log_entry("system_keymap_resolver.py__resolve_from_xmodmap")
        return self._xmodmap_resolver.resolve()

    def _parse_xmodmap_output(self, output: str) -> ResolvedKeymap | None:
        """Parse raw xmodmap -pke output into a keymap.

        Args:
            output: Raw text emitted by ``xmodmap -pke``.

        Returns:
            A :class:`ResolvedKeymap` on success, else ``None``.
        """
        self.log_entry("system_keymap_resolver.py__parse_xmodmap_output")
        return self._xmodmap_resolver._parse_output(output)

    def _resolve_from_dumpkeys(self) -> ResolvedKeymap | None:
        """Resolve keyboard layout using dumpkeys.

        Returns:
            A :class:`ResolvedKeymap` on success, else ``None``.
        """
        self.log_entry("system_keymap_resolver.py__resolve_from_dumpkeys")
        return self._dumpkeys_resolver.resolve()

    def _parse_dumpkeys_output(self, output: str) -> ResolvedKeymap | None:
        """Parse raw dumpkeys --keys-only output into a keymap.

        Args:
            output: Raw text emitted by ``dumpkeys --keys-only``.

        Returns:
            A :class:`ResolvedKeymap` on success, else ``None``.
        """
        self.log_entry("system_keymap_resolver.py__parse_dumpkeys_output")
        return self._dumpkeys_resolver._parse_output(output)

    # ── Shared helper delegation (used by xmodmap & dumpkeys resolvers) ──

    def _keysym_to_char(self, keysym: str | None) -> str | None:
        """Translate a keysym string into a single character.

        Args:
            keysym: The keysym token to translate, or ``None``.

        Returns:
            The mapped character, or ``None`` when untranslatable.
        """
        self.log_entry("system_keymap_resolver.py__keysym_to_char", keysym=keysym)
        return self._xmodmap_resolver._keysym_to_char(keysym)

    def _normalize_keysym(self, keysym: str | None) -> str | None:
        """Normalize a keysym string for lookup.

        Args:
            keysym: The keysym token to normalize, or ``None``.

        Returns:
            The normalized keysym, or ``None`` when not normalizable.
        """
        self.log_entry("system_keymap_resolver.py__normalize_keysym", keysym=keysym)
        return self._xmodmap_resolver._normalize_keysym(keysym)

    def _is_direct_keysym_char(self, keysym: str) -> bool:
        """Return True when the keysym is already a printable character.

        Args:
            keysym: The keysym token to test.

        Returns:
            ``True`` when the keysym is itself a printable character.
        """
        self.log_entry("system_keymap_resolver.py__is_direct_keysym_char", keysym=keysym)
        return self._xmodmap_resolver._is_direct_keysym_char(keysym)

    def _safe_int(self, value: str) -> int | None:
        """Convert a string to int, returning None on failure.

        Args:
            value: The string to parse as a base-10 integer.

        Returns:
            The parsed integer, or ``None`` when parsing fails.
        """
        self.log_entry("system_keymap_resolver.py__safe_int", value=value)
        return self._xmodmap_resolver._safe_int(value)


# Export the non-logging version for direct use (e.g., in tests)
BaseKeymapResolver = _BaseKeymapResolver  # noqa: F811

# Re-export constants and resolver classes at module level for backward compat
__all__ = [
    "ResolvedKeymap",
    "SystemKeymapResolver",
    "BaseKeymapResolver",
    "IGNORED_KEYSYMS",
    "KEYSYM_SYMBOL_MAP",
]
