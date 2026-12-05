"""Resolve which key codes to treat as the section/backtick hotkey."""

from evdev import InputDevice, ecodes

from ..base_component import BaseComponent


class SectionKeycodeResolver(BaseComponent):
    """
    Expands, filters, and validates candidate section key codes based on device capabilities.

    This ensures the interceptor listens for any common section/backtick key codes
    (e.g., `KEY_GRAVE`, `KEY_BACKSLASH`) and avoids treating ordinary layout keys
    such as Nordic `<`/`>` as section hotkeys when their keycode is also named
    `KEY_102ND`.
    """

    def __init__(
        self,
        fallback_candidates: list[int] | None = None,
        char_candidates: list[str] | None = None,
        section_chars: list[str] | None = None,
        logger=None,
    ):
        """
        Initialize the resolver with optional fallback section key candidates.

        Args:
            fallback_candidates: Additional key codes to try beyond the configured list.
            char_candidates: Section-like characters to resolve into key codes.
            section_chars: Characters that are actual hotkey triggers.
            logger: Debug logger instance used for entry logs.
        """
        self.fallback_candidates = fallback_candidates or [
            ecodes.KEY_GRAVE,
            ecodes.KEY_102ND,
            ecodes.KEY_BACKSLASH,
        ]
        self.char_candidates = char_candidates or ["`", "~", "§", "±"]
        self.section_chars = section_chars or ["`", "§", "±", "~"]
        self._keyword_candidates = ("GRAVE", "102ND", "BACKSLASH", "TILDE", "SECTION")
        super().__init__(logger)
        self.log_entry(
            "section_keycode_resolver.py_SectionKeycodeResolver.__init__",
            fallback_candidates=self.codes_to_names(self.fallback_candidates),
            char_candidates=self.char_candidates,
            section_chars=self.section_chars,
            keyword_candidates=self._keyword_candidates,
        )

    def resolve_for_device(
        self,
        configured_keycodes: list[int],
        device: InputDevice,
        translator=None,
    ) -> list[int]:
        """
        Build the final list of section key codes supported by the provided device.

        Args:
            configured_keycodes: Codes supplied via configuration.
            device: The keyboard device whose capabilities should be inspected.
            translator: Optional key translator for deriving codes from characters.
        """
        fallback_candidates = self._filter_fallback_candidates(translator)
        char_candidates = self._char_candidates_to_keycodes(translator)
        heuristic_candidates = self._heuristic_candidates_from_device_with_translator(
            device=device,
            translator=translator,
        )
        merged_candidates = self._merge_candidates(
            configured_keycodes,
            heuristic_candidates,
            char_candidates,
            fallback_candidates,
        )
        key_capabilities = set(device.capabilities().get(ecodes.EV_KEY, []))
        supported = [code for code in merged_candidates if code in key_capabilities]

        self.log_entry(
            "section_keycode_resolver.py_resolve_for_device",
            configured=self.codes_to_names(configured_keycodes),
            fallback_candidates=self.codes_to_names(fallback_candidates),
            char_candidates=self.codes_to_names(char_candidates),
            heuristic=self.codes_to_names(heuristic_candidates),
            merged_candidates=self.codes_to_names(merged_candidates),
            supported=self.codes_to_names(supported),
            device=device,
        )

        return supported or merged_candidates

    def pre_device_candidates(
        self,
        configured_keycodes: list[int],
        translator=None,
    ) -> list[int]:
        """
        Build the merged candidate list before a device is selected.

        Args:
            configured_keycodes: Codes supplied via configuration.
            translator: Optional key translator for deriving codes from characters.
        """
        fallback_candidates = self._filter_fallback_candidates(translator)
        char_candidates = self._char_candidates_to_keycodes(translator)
        merged_candidates = self._merge_candidates(
            configured_keycodes,
            [],
            char_candidates,
            fallback_candidates,
        )
        self.log_entry(
            "section_keycode_resolver.py_pre_device_candidates",
            configured=self.codes_to_names(configured_keycodes),
            fallback_candidates=self.codes_to_names(fallback_candidates),
            char_candidates=self.codes_to_names(char_candidates),
            merged_candidates=self.codes_to_names(merged_candidates),
        )
        return merged_candidates

    def _merge_candidates(
        self,
        configured_keycodes: list[int],
        heuristic_candidates: list[int],
        char_candidates: list[int],
        fallback_candidates: list[int] | None = None,
    ) -> list[int]:
        """Combine configured, heuristic, derived char, and fallback key codes while preserving order and uniqueness.

        Args:
            configured_keycodes: Key codes explicitly configured by the user.
            heuristic_candidates: Key codes inferred from device key names.
            char_candidates: Key codes derived from section characters via the translator.
            fallback_candidates: Optional hardware fallback codes; defaults to
                ``self.fallback_candidates`` when ``None``.

        Returns:
            The merged list of key codes with duplicates removed, source order preserved.
        """
        self.log_entry(
            "section_keycode_resolver.py__merge_candidates",
            configured=self.codes_to_names(configured_keycodes),
            heuristic=self.codes_to_names(heuristic_candidates),
            char_candidates=self.codes_to_names(char_candidates),
        )
        merged: list[int] = []
        seen: set[int] = set()
        for code in (
            list(configured_keycodes)
            + heuristic_candidates
            + char_candidates
            + (fallback_candidates or self.fallback_candidates)
        ):
            if code in seen:
                continue
            merged.append(code)
            seen.add(code)
        return merged

    def _heuristic_candidates_from_device(self, device: InputDevice) -> list[int]:
        """Discover likely section/backtick key codes based on device key names.

        Args:
            device: The evdev input device to inspect.

        Returns:
            Candidate key codes inferred from the device's key capabilities.
        """
        self.log_entry(
            "section_keycode_resolver.py__heuristic_candidates_from_device_entry",
            device=device,
        )
        return self._heuristic_candidates_from_device_with_translator(
            device=device,
            translator=None,
        )

    def _heuristic_candidates_from_device_with_translator(self, device: InputDevice, translator) -> list[int]:
        """Discover likely section/backtick key codes using layout-aware translations.

        Args:
            device: The evdev input device to inspect.
            translator: Optional :class:`KeyTranslator` used to confirm that a
                candidate key code can produce a section character, or ``None``.

        Returns:
            Candidate key codes whose key name matches a section keyword and
            (when a translator is supplied) produce a section character.
        """
        key_capabilities = device.capabilities().get(ecodes.EV_KEY, [])
        candidates: list[int] = []
        for code in key_capabilities:
            name = ecodes.KEY.get(code, "")
            if (
                any(keyword in name for keyword in self._keyword_candidates)
                and self._is_section_candidate_keycode(code=code, translator=translator)
            ):
                candidates.append(code)
        self.log_entry(
            "section_keycode_resolver.py__heuristic_candidates_from_device",
            candidates=self.codes_to_names(candidates),
            device=device,
        )
        return candidates

    def _char_candidates_to_keycodes(self, translator) -> list[int]:
        """Translate known section/backtick characters into key codes via the translator.

        Args:
            translator: Optional :class:`KeyTranslator` used to map characters
                to key codes, or ``None`` to skip translation.

        Returns:
            Key codes corresponding to the configured section characters.
        """
        if not translator:
            return []
        resolved: list[int] = []
        for char in self.char_candidates:
            translation = translator.char_to_keycode(char)
            if not translation:
                continue
            resolved.append(translation[0])
        self.log_entry(
            "section_keycode_resolver.py__char_candidates_to_keycodes",
            char_candidates=self.char_candidates,
            resolved=self.codes_to_names(resolved),
        )
        return resolved

    def _filter_fallback_candidates(self, translator) -> list[int]:
        """Return fallback hardware candidates that still map to hotkey chars.

        Args:
            translator: Optional :class:`KeyTranslator` used to confirm each
                fallback code produces a section character, or ``None``.

        Returns:
            The subset of fallback candidates that can produce a section character.
        """
        self.log_entry("section_keycode_resolver.py__filter_fallback_candidates")
        return [
            code
            for code in self.fallback_candidates
            if self._is_section_candidate_keycode(code=code, translator=translator)
        ]

    def _is_section_candidate_keycode(self, code: int, translator) -> bool:
        """Return whether a hardware candidate can produce an actual hotkey char.

        Args:
            code: The evdev key code to evaluate.
            translator: Optional :class:`KeyTranslator` used to resolve the code's
                base and shifted characters, or ``None`` to accept the code.

        Returns:
            ``True`` when the code maps to a section character, or when no
            translator is supplied or the code has no known characters.
        """
        self.log_entry("section_keycode_resolver.py__is_section_candidate_keycode", code=code)
        if not translator:
            return True

        candidates = (
            translator.keycode_to_char(code),
            translator.keycode_to_shifted_char(code),
        )
        known_characters = [
            character
            for character in candidates
            if isinstance(character, str)
        ]
        if not known_characters:
            return True
        return any(char in self.section_chars for char in known_characters)

    def codes_to_names(self, keycodes: list[int]) -> list[str]:
        """Convert numeric key codes into their ecodes names for logging clarity.

        Args:
            keycodes: The evdev key codes to translate into names.

        Returns:
            A list of ``KEY_*`` names, falling back to the numeric code as a
            string when no name is known.
        """
        self.log_entry("section_keycode_resolver.py_codes_to_names", count=len(keycodes))
        names: list[str] = []
        for code in keycodes:
            try:
                names.append(ecodes.KEY[code])
            except Exception:
                names.append(str(code))
        return names
