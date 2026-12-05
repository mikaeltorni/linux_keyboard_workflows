"""Translate between evdev key codes and human-readable characters."""

from evdev import ecodes

from ..base_component import BaseComponent
from .keymap_resolver import ResolvedKeymap


class KeyTranslator(BaseComponent):
    """Provides helpers to convert between characters and key codes."""

    def __init__(self, system_keymap: ResolvedKeymap | None = None, logger=None):
        """
        Initialize the translator.

        Args:
            system_keymap: Optional detected keymap to prefer over built-in defaults.
            logger: Debug logger instance used for entry logs.
        """
        self.system_keymap = system_keymap
        super().__init__(logger)
        self._code_to_char = self._merge_code_maps(system_keymap)
        self._char_to_code = self._merge_char_maps(system_keymap)
        self._code_to_shifted_char = self._merge_shifted_code_maps(system_keymap)
        self.log_entry(
            "key_translator.py_KeyTranslator.__init__",
            has_system_keymap=bool(system_keymap),
            mapped_chars=len(self._char_to_code),
        )

    def keycode_to_char(self, keycode: int) -> str | None:
        """
        Convert a key code into its character representation when available.

        Args:
            keycode: evdev key code value.
        """
        self.log_verbose(
            "key_translator.py_keycode_to_char",
            keycode=keycode,
        )
        return self._code_to_char.get(keycode)

    def keycode_to_shifted_char(self, keycode: int) -> str | None:
        """
        Convert a key code into the character it produces while Shift is held.

        Args:
            keycode: evdev key code value.
        """
        self.log_verbose(
            "key_translator.py_keycode_to_shifted_char",
            keycode=keycode,
        )
        return self._code_to_shifted_char.get(keycode)

    def char_to_keycode(self, char: str) -> tuple[int, bool] | None:
        """
        Convert a character to a key code and whether a Shift modifier is required.

        Args:
            char: The character to translate into evdev key codes.
        """
        self.log_verbose(
            "key_translator.py_char_to_keycode",
            char=char,
        )
        return self._char_to_code.get(char)

    def _merge_code_maps(self, system_keymap: ResolvedKeymap | None) -> dict[int, str]:
        """Combine default and system-derived code-to-character mappings.

        Args:
            system_keymap: Optional detected keymap whose mappings override
                the built-in defaults, or None to use defaults only.

        Returns:
            Mapping of evdev key codes to their character representation.
        """
        self.log_entry(
            "key_translator.py__merge_code_maps",
            has_system_keymap=bool(system_keymap),
        )
        default_map = self._build_code_to_char()
        if not system_keymap:
            return default_map
        merged = dict(default_map)
        merged.update(system_keymap.code_to_char)
        return merged

    def _merge_char_maps(
        self, system_keymap: ResolvedKeymap | None
    ) -> dict[str, tuple[int, bool]]:
        """Combine default and system-derived character-to-code mappings.

        Args:
            system_keymap: Optional detected keymap whose mappings override
                the built-in defaults, or None to use defaults only.

        Returns:
            Mapping of characters to a ``(keycode, needs_shift)`` tuple.
        """
        self.log_entry(
            "key_translator.py__merge_char_maps",
            has_system_keymap=bool(system_keymap),
        )
        default_map = self._build_char_to_code()
        if not system_keymap:
            return default_map
        merged = dict(default_map)
        merged.update(system_keymap.char_to_code)
        return merged

    def _merge_shifted_code_maps(self, system_keymap: ResolvedKeymap | None) -> dict[int, str]:
        """Build the keycode -> shifted-character map, system layout last.

        Inverts every shift-requiring entry of the char-to-code maps. Default
        (US-style) entries are added first so a detected system keymap can
        override conflicting key codes with the layout's actual shifted symbols.

        Args:
            system_keymap: Optional detected keymap whose shifted entries
                override the built-in defaults, or None to use defaults only.

        Returns:
            Mapping of evdev key codes to the character produced while Shift
            is held.
        """
        self.log_entry(
            "key_translator.py__merge_shifted_code_maps",
            has_system_keymap=bool(system_keymap),
        )
        merged: dict[int, str] = {}
        for char, (code, shifted) in self._build_char_to_code().items():
            if shifted:
                merged[code] = char
        if system_keymap:
            for char, (code, shifted) in system_keymap.char_to_code.items():
                if shifted:
                    merged[code] = char
        return merged

    def _build_code_to_char(self) -> dict[int, str]:
        """Construct the mapping of evdev key codes to characters."""
        self.log_entry("key_translator.py__build_code_to_char")
        mapping: dict[int, str] = {}
        mapping.update(self._build_letter_code_map())
        mapping.update(self._build_digit_code_map())
        mapping.update(self._build_symbol_code_map())
        return mapping

    def _build_letter_code_map(self) -> dict[int, str]:
        """Return keycode mappings for lowercase letters."""
        self.log_entry("key_translator.py__build_letter_code_map")
        return {
            ecodes.KEY_A: "a",
            ecodes.KEY_B: "b",
            ecodes.KEY_C: "c",
            ecodes.KEY_D: "d",
            ecodes.KEY_E: "e",
            ecodes.KEY_F: "f",
            ecodes.KEY_G: "g",
            ecodes.KEY_H: "h",
            ecodes.KEY_I: "i",
            ecodes.KEY_J: "j",
            ecodes.KEY_K: "k",
            ecodes.KEY_L: "l",
            ecodes.KEY_M: "m",
            ecodes.KEY_N: "n",
            ecodes.KEY_O: "o",
            ecodes.KEY_P: "p",
            ecodes.KEY_Q: "q",
            ecodes.KEY_R: "r",
            ecodes.KEY_S: "s",
            ecodes.KEY_T: "t",
            ecodes.KEY_U: "u",
            ecodes.KEY_V: "v",
            ecodes.KEY_W: "w",
            ecodes.KEY_X: "x",
            ecodes.KEY_Y: "y",
            ecodes.KEY_Z: "z",
        }

    def _build_digit_code_map(self) -> dict[int, str]:
        """Return keycode mappings for numeric digits."""
        self.log_entry("key_translator.py__build_digit_code_map")
        return {
            ecodes.KEY_0: "0",
            ecodes.KEY_1: "1",
            ecodes.KEY_2: "2",
            ecodes.KEY_3: "3",
            ecodes.KEY_4: "4",
            ecodes.KEY_5: "5",
            ecodes.KEY_6: "6",
            ecodes.KEY_7: "7",
            ecodes.KEY_8: "8",
            ecodes.KEY_9: "9",
        }

    def _build_symbol_code_map(self) -> dict[int, str]:
        """Return keycode mappings for common punctuation symbols."""
        self.log_entry("key_translator.py__build_symbol_code_map")
        return {
            ecodes.KEY_SPACE: " ",
            ecodes.KEY_SLASH: "/",
            ecodes.KEY_MINUS: "-",
            ecodes.KEY_DOT: ".",
            ecodes.KEY_COMMA: ",",
            ecodes.KEY_APOSTROPHE: "'",
            ecodes.KEY_GRAVE: "`",
            ecodes.KEY_BACKSLASH: "\\",
        }

    def _build_char_to_code(self) -> dict[str, tuple[int, bool]]:
        """Construct the mapping of characters to key codes plus shift requirement."""
        self.log_entry("key_translator.py__build_char_to_code")
        mapping: dict[str, tuple[int, bool]] = {}
        for code, char in self._code_to_char.items():
            mapping[char] = (code, False)

        mapping["_"] = (ecodes.KEY_MINUS, True)
        mapping[":"] = (ecodes.KEY_SEMICOLON, True)
        mapping[";"] = (ecodes.KEY_SEMICOLON, False)
        mapping["`"] = (ecodes.KEY_GRAVE, False)
        mapping["~"] = (ecodes.KEY_GRAVE, True)
        mapping.update(self._build_us_shifted_symbol_map())

        uppercase: dict[str, tuple[int, bool]] = {}
        for code, char in self._code_to_char.items():
            if char.isalpha():
                uppercase[char.upper()] = (code, True)
        mapping.update(uppercase)

        return mapping

    def _build_us_shifted_symbol_map(self) -> dict[str, tuple[int, bool]]:
        """Return US-layout shifted symbol mappings used as a fallback.

        A detected system keymap overrides these per key code (see
        :meth:`_merge_shifted_code_maps`), so they only apply when layout
        detection fails or the layout leaves a key unmapped.
        """
        self.log_entry("key_translator.py__build_us_shifted_symbol_map")
        return {
            "!": (ecodes.KEY_1, True),
            "@": (ecodes.KEY_2, True),
            "#": (ecodes.KEY_3, True),
            "$": (ecodes.KEY_4, True),
            "%": (ecodes.KEY_5, True),
            "^": (ecodes.KEY_6, True),
            "&": (ecodes.KEY_7, True),
            "*": (ecodes.KEY_8, True),
            "(": (ecodes.KEY_9, True),
            ")": (ecodes.KEY_0, True),
            "?": (ecodes.KEY_SLASH, True),
            "<": (ecodes.KEY_COMMA, True),
            ">": (ecodes.KEY_DOT, True),
            '"': (ecodes.KEY_APOSTROPHE, True),
            "|": (ecodes.KEY_BACKSLASH, True),
        }
