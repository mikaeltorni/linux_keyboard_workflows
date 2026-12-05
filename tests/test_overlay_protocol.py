"""Tests for the overlay interface and the no-op NullOverlayController."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.overlay.overlay_protocol import NullOverlayController, OverlayController  # noqa: E402


def test_null_overlay_is_an_overlay_controller():
    """NullOverlayController must satisfy the OverlayController interface."""
    overlay = NullOverlayController()
    assert isinstance(overlay, OverlayController)


def test_null_overlay_methods_are_safe_no_ops():
    """Every lifecycle method must run without raising and return None."""
    overlay = NullOverlayController()
    assert overlay.show("ab") is None
    assert overlay.update("abc") is None
    assert overlay.hide() is None
    assert overlay.shutdown() is None
