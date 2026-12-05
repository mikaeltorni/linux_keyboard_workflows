"""Tests for CaretLocator's deterministic overlay-monitor centring logic."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.overlay.caret_locator import CaretLocator, CaretPosition  # noqa: E402


class _FakeGeometry:
    """Minimal GDK monitor geometry used by overlay-monitor fallback tests."""

    def __init__(self, x: int, y: int, width: int, height: int):
        self.x = x
        self.y = y
        self.width = width
        self.height = height


class _FakeMonitor:
    """Expose the ``get_geometry`` surface used by ``CaretLocator``."""

    def __init__(self, geometry: tuple[int, int, int, int]):
        self._geometry = _FakeGeometry(*geometry)

    def get_geometry(self):
        return self._geometry


class _FakeWorkareaMonitor(_FakeMonitor):
    """A monitor that also reports a panel-reduced work area, like real GDK."""

    def __init__(
        self,
        geometry: tuple[int, int, int, int],
        workarea: tuple[int, int, int, int],
    ):
        super().__init__(geometry)
        self._workarea = _FakeGeometry(*workarea)

    def get_workarea(self):
        return self._workarea


class _FakeDisplay:
    """Model a GDK display with configurable primary-monitor reporting."""

    def __init__(
        self,
        geometries: list[tuple[int, int, int, int]],
        primary_index: int | None = None,
    ):
        self._monitors = [_FakeMonitor(geometry) for geometry in geometries]
        self._primary_index = primary_index

    def get_n_monitors(self):
        return len(self._monitors)

    def get_primary_monitor(self):
        if self._primary_index is None:
            return None
        return self._monitors[self._primary_index]

    def get_monitor(self, index: int):
        return self._monitors[index]


def test_locates_overlay_monitor_center():
    """The overlay anchor is the centre of the selected overlay monitor."""
    locator = CaretLocator(monitor_rect_provider=lambda: (1920, 0, 2560, 1440))
    pos = locator.locate_overlay_monitor_center()
    assert pos == CaretPosition(x=1920 + 2560 // 2, y=1440 // 2, centered=True)


def test_overlay_monitor_rect_returns_current_monitor_geometry():
    """The helper should expose the monitor used for centring."""
    locator = CaretLocator(monitor_rect_provider=lambda: (1920, 0, 2560, 1440))
    assert locator.overlay_monitor_rect() == (1920, 0, 2560, 1440)


def test_overlay_monitor_center_returns_none_without_monitor():
    """Centring fails closed when geometry is unavailable."""
    locator = CaretLocator(monitor_rect_provider=lambda: None)
    assert locator.locate_overlay_monitor_center() is None


def test_injected_offset_monitor_still_centers_on_its_geometry():
    """An injected offset monitor centres on its own geometry."""
    locator = CaretLocator(monitor_rect_provider=lambda: (0, 2160, 3840, 2160))
    pos = locator.locate_overlay_monitor_center()
    assert pos == CaretPosition(x=1920, y=3240, centered=True)


def test_provider_exceptions_are_swallowed():
    """A raising monitor provider must fail closed, not propagate."""
    def boom():
        raise RuntimeError("display gone")

    locator = CaretLocator(monitor_rect_provider=boom)
    assert locator.locate_overlay_monitor_center() is None
    assert locator.overlay_monitor_rect() is None


def test_wayland_display_without_primary_uses_mutter_primary_origin():
    """GTK may omit ``primary`` on Wayland; Mutter still identifies it."""
    display = _FakeDisplay(
        [
            (0, 0, 3840, 2160),
            (3840, 1523, 2160, 3840),
            (0, 2160, 3840, 2160),
        ]
    )
    locator = CaretLocator()

    geometry = locator._primary_monitor_rect_from_display(
        display,
        primary_origin_provider=lambda: (0, 2160),
    )

    assert geometry == (0, 2160, 3840, 2160)


def test_x11_display_uses_lower_configured_primary_instead_of_monitor_zero():
    """The overlay must follow the configured primary even when it is below."""
    display = _FakeDisplay(
        [
            (0, 0, 3840, 2160),
            (3840, 1523, 2160, 3840),
            (0, 2160, 3840, 2160),
        ],
        primary_index=2,
    )
    locator = CaretLocator()

    geometry = locator._primary_monitor_rect_from_display(display)

    assert geometry == (0, 2160, 3840, 2160)


def test_display_falls_back_to_first_monitor_without_primary_origin():
    """A missing primary source retains a safe first-monitor fallback."""
    display = _FakeDisplay([(100, 200, 1920, 1080), (2020, 200, 1920, 1080)])
    locator = CaretLocator()

    geometry = locator._primary_monitor_rect_from_display(
        display,
        primary_origin_provider=lambda: None,
    )

    assert geometry == (100, 200, 1920, 1080)


def test_primary_monitor_rect_excludes_the_desktop_panel_workarea():
    """Centring must use the work area so the bottom task bar stays visible."""
    monitor = _FakeWorkareaMonitor((0, 2160, 3840, 2160), (0, 2160, 3840, 2112))
    display = _FakeDisplay([])
    display._monitors = [monitor]
    display._primary_index = 0
    locator = CaretLocator()

    assert locator._primary_monitor_rect_from_display(display) == (
        0,
        2160,
        3840,
        2112,
    )


def test_primary_monitor_rect_falls_back_when_workarea_is_degenerate():
    """A zero-sized or unreported work area keeps the full monitor geometry."""
    monitor = _FakeWorkareaMonitor((0, 2160, 3840, 2160), (0, 0, 0, 0))
    display = _FakeDisplay([])
    display._monitors = [monitor]
    display._primary_index = 0
    locator = CaretLocator()

    assert locator._primary_monitor_rect_from_display(display) == (
        0,
        2160,
        3840,
        2160,
    )


def test_workarea_centring_leaves_equal_gaps_around_the_overlay():
    """A window centred in the work area gets symmetric visible margins."""
    locator = CaretLocator(monitor_rect_provider=lambda: (0, 2160, 3840, 2112))
    pos = locator.locate_overlay_monitor_center()
    window_height = 1856

    top = pos.y - window_height // 2
    bottom = (2160 + 2112) - (top + window_height)

    assert top - 2160 == bottom
