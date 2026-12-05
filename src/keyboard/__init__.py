"""Keyboard-related components for phrase automation.

This package contains modules for keyboard discovery, key translation,
keymap resolution, and device scoring.

Modules:
    - finder: KeyboardFinder — locates suitable keyboard input devices.
    - translator: KeyTranslator — converts between characters and key codes.
    - section_keycode_resolver: SectionKeycodeResolver — resolves section/backtick key codes.
    - scorer: DeviceScorer — scores candidate keyboard devices.
    - keymap_resolver: SystemKeymapResolver — builds keycode mappings from system layout.
    - resolver_localectl: LocalectlResolver — localectl status parsing.
    - resolver_xmodmap: XmodmapResolver — xmodmap -pke parsing.
    - resolver_dumpkeys: DumpkeysResolver — dumpkeys --keys-only parsing.
    - constants: KEYSYM_SYMBOL_MAP, IGNORED_KEYSYMS — static keysym-to-char mappings.
"""

from .constants import IGNORED_KEYSYMS, KEYSYM_SYMBOL_MAP
from .finder import KeyboardCandidate, RankedKeyboard, KeyboardFinder
from .keymap_resolver import ResolvedKeymap, SystemKeymapResolver
from .scorer import DeviceScorer
from .section_keycode_resolver import SectionKeycodeResolver
from .translator import KeyTranslator

# New resolver modules (extracted from monolithic keymap_resolver)
from .resolver_localectl import LocalectlResolver
from .resolver_xmodmap import XmodmapResolver
from .resolver_dumpkeys import DumpkeysResolver

__all__ = [
    "IGNORED_KEYSYMS",
    "KEYSYM_SYMBOL_MAP",
    "KeyboardCandidate",
    "RankedKeyboard",
    "KeyboardFinder",
    "ResolvedKeymap",
    "SystemKeymapResolver",
    "DeviceScorer",
    "SectionKeycodeResolver",
    "KeyTranslator",
    "LocalectlResolver",
    "XmodmapResolver",
    "DumpkeysResolver",
]
