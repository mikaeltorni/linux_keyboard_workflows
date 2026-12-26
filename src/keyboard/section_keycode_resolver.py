"""Adapt evdev devices and layout translators to native section key selection."""

import sys
from evdev import ecodes

from ..base_component import BaseComponent
from ..native import review_module


class SectionKeycodeResolver(BaseComponent):
    """Resolve the section hotkey before and after selecting a keyboard."""

    def __init__(self, fallback_candidates=None, char_candidates=None, section_chars=None, logger=None):
        """Set up hardware defaults and the configured hotkey characters.
        Parameters: self - resolver; fallback_candidates - hardware codes; char_candidates - symbols to look up; section_chars - accepted triggers; logger - service diagnostics.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} fallback_candidates={fallback_candidates} char_candidates={char_candidates} section_chars={section_chars} logger={type(logger).__name__}", file=sys.stderr)
        super().__init__(logger)
        self.fallback_candidates = fallback_candidates or [
            ecodes.KEY_GRAVE, ecodes.KEY_102ND, ecodes.KEY_BACKSLASH
        ]
        self.char_candidates = char_candidates or ["`", "~", "§", "±"]
        self.section_chars = section_chars or ["`", "§", "±", "~"]
        self._native = review_module()
        print(None, file=sys.stderr)

    def resolve_for_device(self, configured_keycodes, device, translator=None):
        """Prefer candidates advertised by the selected device.
        Parameters: self - resolver; configured_keycodes - explicit codes; device - keyboard; translator - optional layout.
        Returns: ordered section key codes.
        """
        print(f"self={object.__repr__(self)} configured_keycodes={configured_keycodes} device=<device> translator={type(translator).__name__}", file=sys.stderr)
        keys = device.capabilities().get(ecodes.EV_KEY, [])
        heuristic = self._native.section_keys(keys, self.section_chars, translator, ecodes.KEY)
        result = self._merge_candidates(
            configured_keycodes, heuristic, self._char_candidates_to_keycodes(translator),
            self._filter_fallback_candidates(translator), set(keys),
        )
        print(result, file=sys.stderr)
        return result

    def pre_device_candidates(self, configured_keycodes, translator=None):
        """Resolve possible triggers before selecting a keyboard.
        Parameters: self - resolver; configured_keycodes - explicit codes; translator - optional layout.
        Returns: ordered section key codes.
        """
        print(f"self={object.__repr__(self)} configured_keycodes={configured_keycodes} translator={type(translator).__name__}", file=sys.stderr)
        result = self._merge_candidates(
            configured_keycodes, [], self._char_candidates_to_keycodes(translator),
            self._filter_fallback_candidates(translator),
        )
        print(result, file=sys.stderr)
        return result

    def _merge_candidates(self, configured_keycodes, heuristic_candidates, char_candidates,
                          fallback_candidates=None, available=None):
        """Combine candidate lists by priority.
        Parameters: self - resolver; configured_keycodes - explicit codes; heuristic_candidates - hardware matches; char_candidates - layout matches; fallback_candidates - defaults; available - device keys.
        Returns: unique ordered codes.
        """
        print(f"self={object.__repr__(self)} configured_keycodes={configured_keycodes} heuristic_candidates={heuristic_candidates} char_candidates={char_candidates} fallback_candidates={fallback_candidates} available={available}", file=sys.stderr)
        result = self._native.merge_keys([
            list(configured_keycodes), heuristic_candidates, char_candidates,
            fallback_candidates or self.fallback_candidates,
        ], available)
        print(result, file=sys.stderr)
        return result

    def _heuristic_candidates_from_device(self, device):
        """Find hardware candidates without a layout.
        Parameters: self - resolver; device - keyboard.
        Returns: possible hardware triggers.
        """
        print(f"self={object.__repr__(self)} device=<device>", file=sys.stderr)
        result = self._heuristic_candidates_from_device_with_translator(device, None)
        print(result, file=sys.stderr)
        return result

    def _heuristic_candidates_from_device_with_translator(self, device, translator):
        """Check hardware names against the layout.
        Parameters: self - resolver; device - keyboard; translator - optional layout.
        Returns: compatible hardware triggers.
        """
        print(f"self={object.__repr__(self)} device=<device> translator={type(translator).__name__}", file=sys.stderr)
        keys = device.capabilities().get(ecodes.EV_KEY, [])
        result = self._native.section_keys(keys, self.section_chars, translator, ecodes.KEY)
        print(result, file=sys.stderr)
        return result

    def _char_candidates_to_keycodes(self, translator):
        """Look up configured symbols.
        Parameters: self - resolver; translator - optional layout.
        Returns: translated key codes.
        """
        print(f"self={object.__repr__(self)} translator={type(translator).__name__}", file=sys.stderr)
        result = self._native.section_strokes(self.char_candidates, translator)
        print(result, file=sys.stderr)
        return result

    def _filter_fallback_candidates(self, translator):
        """Check fallback keys against the current layout.
        Parameters: self - resolver; translator - optional layout.
        Returns: compatible fallback keys.
        """
        print(f"self={object.__repr__(self)} translator={type(translator).__name__}", file=sys.stderr)
        result = self._native.section_keys(self.fallback_candidates, self.section_chars, translator)
        print(result, file=sys.stderr)
        return result

    def codes_to_names(self, keycodes):
        """Look up the evdev label of each code.
        Parameters: self - resolver; keycodes - evdev codes.
        Returns: labels or numeric strings for unknown codes.
        """
        print(f"self={object.__repr__(self)} keycodes={keycodes}", file=sys.stderr)
        result = [ecodes.KEY.get(code, str(code)) for code in keycodes]
        print(result, file=sys.stderr)
        return result
