"""Geometry and mixed code layout using a headless overlay."""

from types import SimpleNamespace
import pytest

from tests.test_overlay_helper_placement_support import _make_reusable_overlay
from src.overlay.history_code import CODE_ROW_START


@pytest.mark.parametrize("value, expected", [(None, None), (0, None), ("0", 1), (-9, 1), ("bad", None), ("512", 512)])
def test_viewport_and_wrap_width(value, expected):
    """Treat both width inputs consistently without a label probe.
    Parameters: value - requested width; expected - effective width.
    Returns: None.
    """
    print(f"value={value} expected={expected}")
    overlay = _make_reusable_overlay()
    overlay._label = None
    overlay._apply_wrap_request = lambda: None
    overlay.set_viewport_width(value)
    overlay.set_max_width(value)
    assert overlay._viewport_width_px == overlay._max_width == expected
    print(None)


@pytest.mark.parametrize("visible, size, expected", [
    (True, (18, 30), (-40, 8, 18, 30)),
    (False, (18, 30), None),
    (True, (0, 30), None),
    (True, (18, -1), None),
    (True, None, None),
])
def test_mapped_screen_bounds(visible, size, expected):
    """Report a rectangle only when a mapped window has usable dimensions.
    Parameters: visible - mapped state; size - reported dimensions; expected - usable bounds.
    Returns: None.
    """
    print(f"visible={visible} size={size} expected={expected}")
    overlay = _make_reusable_overlay()
    overlay._window = SimpleNamespace(
        get_visible=lambda: visible, get_position=lambda: (-40, 8), get_size=lambda: size,
    )
    assert overlay.screen_rect() == expected
    print(None)


def test_code_rows_separate_wrapped_prose():
    """Preserve adjacent code rows and wrap surrounding Unicode prose.
    Parameters: none
    Returns: None.
    """
    print("parameters=none")
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 4
    code = CODE_ROW_START + "x = '漢字'"
    assert overlay._wrapped_display_text(f"abcde\n{code}\n{code}\néabcd") == (
        f"abcd\ne\n{code}\n{code}\néabc\nd"
    )
    print(None)


@pytest.mark.parametrize("primary, expected", [
    ("missing", 1600), ("empty", 1600), (None, 240), (-1, 240), (99, 1232), ("object", 1232),
])
def test_primary_monitor_width(monkeypatch, primary, expected):
    """Use monitor margins, clamp indices and support legacy object results.
    Parameters: monkeypatch - temporary GDK stub; primary - display scenario; expected - wrap width.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} primary={primary} expected={expected}")
    from src.overlay import overlay_window

    monitors = [
        SimpleNamespace(get_geometry=lambda w=w: SimpleNamespace(x=0, y=0, width=w, height=800))
        for w in (200, 1280)
    ]
    display = SimpleNamespace(
        get_n_monitors=lambda: 0 if primary == "empty" else 2,
        get_primary_monitor=lambda: monitors[1] if primary == "object" else primary,
        get_monitor=monitors.__getitem__,
    )
    api = SimpleNamespace(get_default=lambda: None if primary == "missing" else display)
    monkeypatch.setattr(overlay_window.Gdk, "Display", api, raising=False)
    assert _make_reusable_overlay()._default_wrap_width() == expected
    print(None)
