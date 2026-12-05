"""Tests for src/base_component.py — BaseComponent class."""

from unittest.mock import MagicMock, patch

import pytest

from src.base_component import BaseComponent


class TestBaseComponent:
    """Test suite for the BaseComponent class."""

    def test_init_with_no_logger_creates_default(self):
        """BaseComponent should create a default DebugLogger when none is provided."""
        component = BaseComponent()
        assert component.logger is not None
        assert hasattr(component.logger, "log_entry")

    def test_init_with_provided_logger_uses_it(self):
        """BaseComponent should use the provided logger instance."""
        mock_logger = MagicMock()
        component = BaseComponent(logger=mock_logger)
        assert component.logger == mock_logger

    def test_log_entry_delegates_to_logger(self, mocker):
        """log_entry should call the logger with inferred caller and sanitized params."""
        mock_logger = MagicMock()
        # Patch __init__ to avoid double log_entry calls during construction
        with patch.object(BaseComponent, '__init__', lambda self, logger=None: None):
            component = BaseComponent.__new__(BaseComponent)
            component.logger = mock_logger
        
        component.log_entry("test_module_test_function", param1="value1")
        mock_logger.log_entry.assert_called_once_with(
            "test_base_component.py:test_log_entry_delegates_to_logger", param1="value1"
        )

    def test_sanitize_params_string(self):
        """_sanitize_params should pass through strings unchanged."""
        component = BaseComponent()
        result = component._sanitize_params({"name": "test"})
        assert result["name"] == "test"

    def test_sanitize_params_int(self):
        """_sanitize_params should pass through integers unchanged."""
        component = BaseComponent()
        result = component._sanitize_params({"count": 42})
        assert result["count"] == 42

    def test_sanitize_params_bool(self):
        """_sanitize_params should pass through booleans unchanged."""
        component = BaseComponent()
        result = component._sanitize_params({"flag": True})
        assert result["flag"] is True

    def test_sanitize_params_none(self):
        """_sanitize_params should pass through None unchanged."""
        component = BaseComponent()
        result = component._sanitize_params({"value": None})
        assert result["value"] is None

    def test_sanitize_params_simple_list(self):
        """_sanitize_params should pass through lists of primitives unchanged."""
        component = BaseComponent()
        result = component._sanitize_params({"items": [1, "two", 3.0]})
        assert result["items"] == [1, "two", 3.0]

    def test_sanitize_params_complex_object(self):
        """_sanitize_params should replace complex objects with their class name."""
        component = BaseComponent()

        class CustomClass:
            pass

        obj = CustomClass()
        result = component._sanitize_params({"obj": obj})
        assert result["obj"] == "CustomClass"

    def test_sanitize_params_list_with_objects(self):
        """_sanitize_params should replace lists containing non-primitives with their type."""
        component = BaseComponent()

        class CustomClass:
            pass

        obj = CustomClass()
        result = component._sanitize_params({"items": [1, obj]})
        # List contains a non-primitive object, so it gets replaced by its type name
        assert result["items"] == "list"
