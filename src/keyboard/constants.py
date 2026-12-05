"""Constants for keyboard layout keymap resolution.

This module provides static mappings used by the system keymap resolver to
translate keysym names into characters, including Nordic letters.

Modules:
    - KEYSYM_SYMBOL_MAP: Mapping of X11 keysym names to single-character strings.
    - IGNORED_KEYSYMS: Set of keysym names that should be skipped during resolution.
    - keysym_to_mapped_char: Case-preserving lookup into KEYSYM_SYMBOL_MAP.
"""

KEYSYM_SYMBOL_MAP = {
    "space": " ",
    "slash": "/",
    "backslash": "\\",
    "minus": "-",
    "underscore": "_",
    "period": ".",
    "comma": ",",
    "colon": ":",
    "semicolon": ";",
    "apostrophe": "'",
    "quotedbl": '"',
    "question": "?",
    "exclam": "!",
    "at": "@",
    "numbersign": "#",
    "dollar": "$",
    "percent": "%",
    "asciicircum": "^",
    "ampersand": "&",
    "asterisk": "*",
    "parenleft": "(",
    "parenright": ")",
    "plus": "+",
    "equal": "=",
    "less": "<",
    "greater": ">",
    "braceleft": "{",
    "braceright": "}",
    "bracketleft": "[",
    "bracketright": "]",
    "bar": "|",
    "grave": "`",
    "asciitilde": "~",
    "section": "§",
    "plusminus": "±",
    "adiaeresis": "ä",
    "odiaeresis": "ö",
    "aring": "å",
}

IGNORED_KEYSYMS = {"nosymbol", "voidsymbol"}


def keysym_to_mapped_char(keysym: str, normalized: str) -> str | None:
    """Return the character for a named keysym, preserving letter case.

    Lookup uses ``normalized`` (the lowercased keysym). Named letter keysyms
    such as ``Adiaeresis`` therefore still produce ``Ä``.

    Args:
        keysym: Original keysym token, used only for case.
        normalized: Lowercased keysym used as the map key.

    Returns:
        The mapped character, or ``None`` when the keysym is unknown.
    """
    mapped = KEYSYM_SYMBOL_MAP.get(normalized)
    if mapped is None:
        return None
    if keysym[:1].isupper() and mapped.isalpha():
        return mapped.upper()
    return mapped
