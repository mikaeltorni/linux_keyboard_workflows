"""Tests for src/section_keycode_resolver.py — SectionKeycodeResolver."""

from unittest.mock import MagicMock, patch

import pytest

from evdev import ecodes


class TestSectionKeycodeResolver:
    """Test suite for SectionKeycodeResolver."""

    def test_init_default_fallback_candidates(self):
        """__init__ should set default fallback candidates."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        resolver = SectionKeycodeResolver()
        assert ecodes.KEY_GRAVE in resolver.fallback_candidates
        assert ecodes.KEY_102ND in resolver.fallback_candidates
        assert ecodes.KEY_BACKSLASH in resolver.fallback_candidates

    def test_init_default_char_candidates(self):
        """__init__ should set default character candidates."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        resolver = SectionKeycodeResolver()
        assert "`" in resolver.char_candidates
        assert "~" in resolver.char_candidates
        assert "§" in resolver.char_candidates
        assert "±" in resolver.char_candidates

    def test_codes_to_names_returns_ecodes_names(self):
        """codes_to_names should convert key codes to their ecodes names."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        resolver = SectionKeycodeResolver()
        result = resolver.codes_to_names([ecodes.KEY_GRAVE, ecodes.KEY_A])
        assert "KEY_GRAVE" in result
        assert "KEY_A" in result

    def test_codes_to_names_handles_unknown_codes(self):
        """codes_to_names should return the numeric code for unknown key codes."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        resolver = SectionKeycodeResolver()
        # 9999 is likely not a valid keycode
        result = resolver.codes_to_names([9999])
        assert "9999" in result

    def test_merge_candidates_preserves_order_and_uniqueness(self):
        """_merge_candidates should preserve order and remove duplicates."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        resolver = SectionKeycodeResolver()
        configured = [ecodes.KEY_GRAVE, ecodes.KEY_A]
        heuristic = [ecodes.KEY_102ND, ecodes.KEY_GRAVE]  # GRAVE is duplicate
        char = [ecodes.KEY_BACKSLASH]

        result = resolver._merge_candidates(configured, heuristic, char)
        assert len(result) == 4  # GRAVE appears only once
        assert result.index(ecodes.KEY_GRAVE) < result.index(ecodes.KEY_102ND)

    def test_heuristic_candidates_from_device_finds_keywords(self):
        """_heuristic_candidates_from_device should find codes with keyword matches."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        resolver = SectionKeycodeResolver()

        mock_device = MagicMock()
        # Simulate a device that supports KEY_GRAVE and KEY_A
        mock_device.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_GRAVE, ecodes.KEY_A, ecodes.KEY_102ND]
        }

        candidates = resolver._heuristic_candidates_from_device(mock_device)
        assert ecodes.KEY_GRAVE in candidates
        assert ecodes.KEY_102ND in candidates
        # KEY_A should not be included (no keyword match)
        assert ecodes.KEY_A not in candidates

    def test_heuristic_skips_nordic_less_greater_for_section_translator(self):
        """_heuristic_candidates_from_device should skip < > keys on fi/se layouts."""
        from src.keyboard.resolver_localectl import LocalectlResolver
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver
        from src.keyboard.translator import KeyTranslator

        system_keymap = LocalectlResolver()._build_keymap("fi")
        assert system_keymap is not None
        translator = KeyTranslator(system_keymap=system_keymap)
        resolver = SectionKeycodeResolver()

        mock_device = MagicMock()
        mock_device.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_GRAVE, ecodes.KEY_102ND]
        }

        candidates = resolver._heuristic_candidates_from_device_with_translator(
            mock_device, translator
        )

        assert ecodes.KEY_GRAVE in candidates
        assert ecodes.KEY_102ND not in candidates

    def test_char_candidates_to_keycodes_returns_empty_without_translator(self):
        """_char_candidates_to_keycodes should return empty list when translator is None."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        resolver = SectionKeycodeResolver()
        result = resolver._char_candidates_to_keycodes(translator=None)
        assert result == []

    def test_char_candidates_to_keycodes_uses_translator(self):
        """_char_candidates_to_keycodes should use translator to resolve characters."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.side_effect = lambda c: {
            "`": (ecodes.KEY_GRAVE, False),
            "~": None,  # untranslatable
        }.get(c)

        resolver = SectionKeycodeResolver(char_candidates=["`", "~"])
        result = resolver._char_candidates_to_keycodes(mock_translator)

        assert ecodes.KEY_GRAVE in result
        assert len(result) == 1  # Only ` is translatable

    def test_pre_device_candidates_merges_configured_and_char(self):
        """pre_device_candidates should merge configured and char candidates."""
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_GRAVE, False)

        resolver = SectionKeycodeResolver(
            fallback_candidates=[ecodes.KEY_102ND],
            char_candidates=["`"],
        )

        result = resolver.pre_device_candidates(
            configured_keycodes=[ecodes.KEY_A], translator=mock_translator
        )

        assert ecodes.KEY_A in result  # from configured
        assert ecodes.KEY_GRAVE in result  # from char translation
        assert ecodes.KEY_102ND in result  # fallback

    def test_resolve_for_device_skips_nordic_less_greater_keycode(self):
        """resolve_for_device should not add < > as a section hotkey on fi/se."""
        from src.keyboard.resolver_localectl import LocalectlResolver
        from src.keyboard.section_keycode_resolver import SectionKeycodeResolver
        from src.keyboard.translator import KeyTranslator

        system_keymap = LocalectlResolver()._build_keymap("se")
        assert system_keymap is not None
        translator = KeyTranslator(system_keymap=system_keymap)
        resolver = SectionKeycodeResolver()

        mock_device = MagicMock()
        mock_device.capabilities.return_value = {
            ecodes.EV_KEY: [ecodes.KEY_GRAVE, ecodes.KEY_102ND]
        }

        result = resolver.resolve_for_device(
            configured_keycodes=[ecodes.KEY_GRAVE],
            device=mock_device,
            translator=translator,
        )

        assert ecodes.KEY_GRAVE in result
        assert ecodes.KEY_102ND not in result
