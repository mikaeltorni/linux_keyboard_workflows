"""Adapt command output to the server's ordered keymap dictionaries."""

import sys
from evdev import ecodes
from ..base_component import BaseComponent
from ..native import review_module
from .constants import KEYSYM_SYMBOL_MAP, IGNORED_KEYSYMS


class KeyTable(BaseComponent):
    """Common resolver interface for X11 and console key tables."""

    x11 = False

    def _parse_output(self, output):
        """Decode command output with the active key numbering.
        Parameters: self - source resolver; output - command output.
        Returns: resolved keymap or None.
        """
        print(f"self={object.__repr__(self)} output=<layout>", file=sys.stderr)
        from .keymap_resolver import ResolvedKeymap
        tables = review_module().parse_keymap(
            output, self.x11, self._valid_keycodes, KEYSYM_SYMBOL_MAP, IGNORED_KEYSYMS
        )
        result = ResolvedKeymap(*tables) if tables else None
        print("result=<layout>", file=sys.stderr)
        return result

    def _extract_keysyms(self, keysyms):
        """Decode the first two symbol columns.
        Parameters: self - source resolver; keysyms - symbol columns.
        Returns: base and shifted characters or None for absent columns.
        """
        print(f"self={object.__repr__(self)} keysyms=<layout>", file=sys.stderr)
        result = tuple(self._keysym_to_char(token) for token in [*keysyms[:2], None, None][:2])
        print("result=<layout>", file=sys.stderr)
        return result

    def _keysym_to_char(self, keysym):
        """Decode a layout symbol.
        Parameters: self - source resolver; keysym - optional symbol.
        Returns: associated character or None.
        """
        print(f"self={object.__repr__(self)} keysym=<layout>", file=sys.stderr)
        result = review_module().key_symbol(keysym or "", KEYSYM_SYMBOL_MAP, IGNORED_KEYSYMS)
        print("result=<layout>", file=sys.stderr)
        return result

    def _normalize_keysym(self, keysym):
        """Normalize a symbol for lookup.
        Parameters: self - source resolver; keysym - optional symbol.
        Returns: normalized name or None for ignored symbols.
        """
        print(f"self={object.__repr__(self)} keysym=<layout>", file=sys.stderr)
        name = keysym.lower() if keysym else None
        result = None if name in IGNORED_KEYSYMS else name
        print("result=<layout>", file=sys.stderr)
        return result

    def _is_direct_keysym_char(self, keysym):
        """Recognize printable literals.
        Parameters: self - source resolver; keysym - symbol text.
        Returns: whether one printable character is present.
        """
        print(f"self={object.__repr__(self)} keysym=<layout>", file=sys.stderr)
        result = len(keysym) == 1 and keysym.isprintable()
        print(result, file=sys.stderr)
        return result

    def _safe_int(self, value):
        """Parse a possible key code.
        Parameters: self - source resolver; value - numeric token.
        Returns: integer or None on invalid input.
        """
        print(f"self={object.__repr__(self)} value={value}", file=sys.stderr)
        try:
            result = int(value)
        except (TypeError, ValueError):
            result = None
        print(result, file=sys.stderr)
        return result

    @property
    def _valid_keycodes(self):
        """Collect supported keyboard codes.
        Parameters: self - source resolver.
        Returns: evdev codes named KEY_*.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = {code for name, code in ecodes.ecodes.items() if str(name).startswith("KEY_")}
        print("result=<layout>", file=sys.stderr)
        return result
