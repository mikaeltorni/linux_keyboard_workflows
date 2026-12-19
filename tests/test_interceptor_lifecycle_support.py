"""Shared helpers for tests/test_interceptor_lifecycle_*.py (split from tests/test_interceptor_lifecycle.py)."""



import os


import threading


from unittest.mock import MagicMock, patch



import pytest


from src.interceptor import (  # noqa: E402
    HotkeyInterceptor,
    InputForwardingStalledError,
    KeyboardTopologyChangedError,
    PointerCapture,
    _order_keyboard_batch,
)


from src.keyboard.finder import NoKeyboardDevicesError
