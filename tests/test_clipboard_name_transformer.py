"""Tests for src/clipboard_name_transformer.py — ClipboardNameTransformer."""

from unittest.mock import MagicMock, patch

import pytest


class TestClipboardNameTransformer:
    """Test suite for ClipboardNameTransformer."""

    def test_init_with_logger(self):
        """__init__ should accept a logger parameter."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        mock_logger = MagicMock()
        transformer = ClipboardNameTransformer(logger=mock_logger)
        assert transformer.logger is not None

    def test_transform_simple_text(self):
        """transform() should convert simple text to underscore-separated format."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        result = transformer.transform("Some Text Here")
        assert result == "Some_Text_Here"

    def test_transform_preserves_acronyms(self):
        """transform() should preserve uppercase acronyms."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        result = transformer.transform("SOC Agent SIEM Query")
        assert result == "SOC_Agent_SIEM_Query"

    def test_transform_handles_special_characters(self):
        """transform() should treat special characters as token boundaries."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        result = transformer.transform("text-with_special.chars")
        assert result == "Text_With_Special_Chars"

    def test_transform_handles_numbers(self):
        """transform() should preserve numeric tokens as-is."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        result = transformer.transform("test123 value456")
        assert "123" in result
        assert "456" in result

    def test_transform_empty_string(self):
        """transform() should return empty string for empty input."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        result = transformer.transform("")
        assert result == ""

    def test_transform_only_whitespace(self):
        """transform() should return empty string for whitespace-only input."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        result = transformer.transform("   ")
        assert result == ""

    def test_normalize_token_uppercase_preserved(self):
        """_normalize_token() should preserve uppercase tokens."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        assert transformer._normalize_token("SOC") == "SOC"

    def test_normalize_token_numeric_preserved(self):
        """_normalize_token() should preserve numeric tokens."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        assert transformer._normalize_token("123") == "123"

    def test_normalize_token_lowercase_capitalized(self):
        """_normalize_token() should capitalize lowercase tokens."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        assert transformer._normalize_token("hello") == "Hello"

    def test_normalize_token_mixed_case_preserved(self):
        """_normalize_token() should preserve mixed-case tokens."""
        from src.clipboard_name_transformer import ClipboardNameTransformer

        transformer = ClipboardNameTransformer()
        assert transformer._normalize_token("HeLLo") == "HeLLo"
